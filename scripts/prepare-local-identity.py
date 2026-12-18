"""Prepare local identity secrets after read-only prerequisite checks; never call providers."""

from __future__ import annotations

import base64
import os
from pathlib import Path
import re
import secrets
import tempfile

from dotenv import dotenv_values
import psycopg

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
DB_ENV = ROOT.parent / "GRP_DB" / ".env"
KEYS = (
    "IDENTITY_CHALLENGE_ENCRYPTION_KEY",
    "IDENTITY_BINDING_HMAC_KEY",
    "IDENTITY_SESSION_HMAC_KEY",
)


def main() -> None:
    values = dotenv_values(ENV)
    db = dotenv_values(DB_ENV)
    if values.get("APP_ENV", "development") != "development":
        raise SystemExit("Identity preparation only supports the local development environment.")
    if str(values.get("MSG91_ENABLED", "")).lower() != "true":
        raise SystemExit("MSG91 must be enabled in the local backend configuration.")
    for name in ("MSG91_AUTH_KEY", "MSG91_WIDGET_ID"):
        value = (values.get(name) or "").strip()
        if not value or value.lower() in {
            "change-me",
            "changeme",
            "your-key",
            "your-widget-id",
            "placeholder",
        }:
            raise SystemExit(f"{name} is missing or is a placeholder.")
    if (
        db.get("POSTGRES_HOST_PORT") != "55435"
        or db.get("POSTGRES_DB") != "grp_dev"
        or not db.get("APP_DB_PASSWORD")
    ):
        raise SystemExit("The configured database does not match the authorized local database.")
    checks = {
        "contact read": "has_table_privilege(current_user,'grp.user_contacts','SELECT')",
        "contact insert": "has_table_privilege(current_user,'grp.user_contacts','INSERT')",
        "address read": "has_table_privilege(current_user,'grp.user_addresses','SELECT')",
        "address insert": "has_table_privilege(current_user,'grp.user_addresses','INSERT')",
        "challenge read": "has_table_privilege(current_user,'grp.auth_challenges','SELECT')",
        "challenge insert": "has_table_privilege(current_user,'grp.auth_challenges','INSERT')",
        "session read": "has_table_privilege(current_user,'grp.auth_sessions','SELECT')",
        "session insert": "has_table_privilege(current_user,'grp.auth_sessions','INSERT')",
        "rate-limit read": "has_table_privilege(current_user,'grp.auth_rate_limits','SELECT')",
        "rate-limit insert": "has_table_privilege(current_user,'grp.auth_rate_limits','INSERT')",
        "rate-limit update": "has_column_privilege(current_user,'grp.auth_rate_limits','attempts','UPDATE')",
        "user creation": "has_column_privilege(current_user,'grp.users','first_name','INSERT')",
        "user read": "has_column_privilege(current_user,'grp.users','user_id','SELECT')",
        "account activation": "has_column_privilege(current_user,'grp.users','account_state','UPDATE')",
        "challenge consumption": "has_column_privilege(current_user,'grp.auth_challenges','state','UPDATE')",
        "challenge provider handle": "has_column_privilege(current_user,'grp.auth_challenges','provider_request_ciphertext','UPDATE')",
        "session revocation": "has_column_privilege(current_user,'grp.auth_sessions','revoked_at','UPDATE')",
        "email verification": "has_column_privilege(current_user,'grp.user_contacts','verified_at','UPDATE')",
        "profile update": "has_column_privilege(current_user,'grp.user_addresses','address_line1','UPDATE')",
        "geographic reads": "(SELECT bool_and(has_column_privilege(current_user,'grp.geo_areas',c,'SELECT')) FROM unnest(ARRAY['area_id','country_id','parent_area_id','area_kind','name_en','name_te','is_active']) AS c) AND (SELECT bool_and(has_column_privilege(current_user,'grp.countries',c,'SELECT')) FROM unnest(ARRAY['country_id','country_code','country_name','is_active','is_service_country']) AS c)",
        "identity sequences": "has_sequence_privilege(current_user,'grp.users_user_id_seq','USAGE') AND has_sequence_privilege(current_user,'grp.user_contacts_contact_id_seq','USAGE') AND has_sequence_privilege(current_user,'grp.user_addresses_address_id_seq','USAGE')",
        "failure audit": "has_function_privilege(current_user,'grp_audit.record_auth_failure(uuid,text)','EXECUTE')",
        "no audit reads": "NOT has_table_privilege(current_user,'grp_audit.events','SELECT')",
        "no password reads": "NOT has_column_privilege(current_user,'grp.users','password_hash','SELECT')",
        "no schema creation": "NOT has_schema_privilege(current_user,'grp','CREATE')",
        "not superuser": "NOT (SELECT rolsuper FROM pg_roles WHERE rolname=current_user)",
    }
    with psycopg.connect(
        host="127.0.0.1",
        port=55435,
        dbname="grp_dev",
        user="grp_app",
        password=db["APP_DB_PASSWORD"],
        connect_timeout=3,
    ) as conn:
        with conn.cursor() as cur:
            for label, expression in checks.items():
                cur.execute("SELECT " + expression)
                if cur.fetchone()[0] is not True:
                    raise SystemExit(f"Database prerequisite failed: {label}.")
    print("Local application database permissions passed.")

    original = ENV.read_text(encoding="utf-8")
    for name in (*KEYS, "IDENTITY_ENABLED"):
        if len(re.findall(r"^\s*" + name + r"\s*=", original, re.MULTILINE)) > 1:
            raise SystemExit(f"Duplicate {name} entries need manual reconciliation.")
    key_values = {}
    for name in KEYS:
        value = (values.get(name) or "").strip()
        if value:
            try:
                decoded = base64.b64decode(value, altchars=b"-_", validate=True)
            except (ValueError, TypeError):
                raise SystemExit(f"Existing {name} is invalid; it was not replaced.") from None
            if len(decoded) != 32:
                raise SystemExit(f"Existing {name} has an invalid length; it was not replaced.")
        else:
            decoded = secrets.token_bytes(32)
            value = base64.urlsafe_b64encode(decoded).decode("ascii")
        key_values[name] = (value, decoded)
    if len({item[1] for item in key_values.values()}) != 3:
        raise SystemExit("Existing identity keys are not distinct; no keys were replaced.")
    updated = original
    for name, value in [(key, key_values[key][0]) for key in KEYS] + [("IDENTITY_ENABLED", "true")]:
        pattern = r"^\s*" + name + r"\s*=.*$"
        if re.search(pattern, updated, re.MULTILINE):
            updated = re.sub(
                pattern, lambda _: name + "=" + value, updated, count=1, flags=re.MULTILINE
            )
        else:
            updated = updated.rstrip("\r\n") + "\n" + name + "=" + value + "\n"
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="", dir=ROOT, delete=False
        ) as out:
            temp_path = Path(out.name)
            out.write(updated)
        os.replace(temp_path, ENV)
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()
    print(
        "Identity keys are valid and enabled in the local backend configuration; provider credentials were preserved."
    )
    print(
        "No provider request was made. Restart the independent API process to load configuration changes."
    )


if __name__ == "__main__":
    main()
