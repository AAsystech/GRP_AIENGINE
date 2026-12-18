"""Explicit live synthetic submission; leaves its committed fixture for review."""

import asyncio
import argparse
import base64
import hashlib
from pathlib import Path
import sys
import time
from uuid import UUID, uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from grp_app.config import AppConfig
from grp_app.identity_contracts import new_session_token, session_digest
from grp_app.main import app
from grp_app.providers.openrouter import (
    SYNTHETIC_GUNTUR_AUDIO_SHA256,
    SYNTHETIC_GUNTUR_WEBM_SHA256,
    SYNTHETIC_GUNTUR_PRONUNCIATION_SHA256,
    SYNTHETIC_TELUGU_ROAD_ALT_AUDIO_SHA256,
    SYNTHETIC_TELUGU_ROAD_NO_LOCATION_SHA256,
    SYNTHETIC_TELUGU_ROAD_GENERIC_SHA256,
    SYNTHETIC_TEXT,
    SyntheticFixturePolicy,
)


def main(
    audio_path: Path | None = None,
    marker: UUID | None = None,
    telugu: bool = False,
    location_typo: bool = False,
    ambiguous: bool = False,
    telugu_location: bool = False,
    missing_location: bool = False,
    road: bool = False,
    case: str | None = None,
):
    config = AppConfig()
    label = "audio" if audio_path else "Telugu text" if telugu else "text"
    fixture = (
        case
        if case
        else "road_te"
        if telugu
        else "water_guntur_typo_en"
        if location_typo
        else "drain_ambiguous_en"
        if ambiguous
        else "water_guntur_te_script"
        if telugu_location
        else "water_unspecified_en"
        if missing_location
        else "road_guntur_en"
        if road
        else "water_guntur_en"
    )
    audio = None
    audio_format = "wav"
    if audio_path:
        if audio_path.stat().st_size > 10_000_000:
            print("Synthetic audio smoke: invalid fixture", flush=True)
            return 1
        audio = audio_path.read_bytes()
        audio_digest = hashlib.sha256(audio).hexdigest()
        if audio_digest == SYNTHETIC_GUNTUR_PRONUNCIATION_SHA256:
            fixture = "water_guntur_pronunciation_en"
        elif audio_digest == SYNTHETIC_GUNTUR_WEBM_SHA256:
            fixture = "water_guntur_webm_en"
            audio_format = "webm"
        elif audio_digest == SYNTHETIC_TELUGU_ROAD_ALT_AUDIO_SHA256:
            fixture = "road_te_short_alt"
            label = "Telugu audio"
        elif audio_digest == SYNTHETIC_TELUGU_ROAD_NO_LOCATION_SHA256:
            fixture = "road_te_no_location"
            label = "Telugu audio"
        elif audio_digest == SYNTHETIC_TELUGU_ROAD_GENERIC_SHA256:
            fixture = "road_te_generic"
            label = "Telugu audio"
        elif audio_digest != SYNTHETIC_GUNTUR_AUDIO_SHA256:
            print("Synthetic audio smoke: fixture digest mismatch", flush=True)
            return 1
    if not config.openrouter_api_key.get_secret_value().strip():
        print(f"Synthetic {label} smoke: AI provider credential unavailable", flush=True)
        return 1
    token = new_session_token()
    session_key = base64.b64decode(
        config.identity_session_hmac_key.get_secret_value(), altchars=b"-_"
    )
    token_hash = session_digest(token, session_key)
    user_id = ticket_id = None
    try:
        with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
            with conn.transaction():
                cur = conn.execute(
                    """WITH RECURSIVE chain AS (
                         SELECT org_unit_id AS incident,org_unit_id,parent_org_unit_id,ARRAY[org_unit_id] AS seen
                         FROM grp.org_units WHERE lower(org_name)='guntur' AND org_type='DISTRICT' AND is_active IS TRUE
                         UNION ALL SELECT c.incident,p.org_unit_id,p.parent_org_unit_id,c.seen||p.org_unit_id
                         FROM chain c JOIN grp.org_units p ON p.org_unit_id=c.parent_org_unit_id
                         WHERE p.is_active IS TRUE AND NOT p.org_unit_id=ANY(c.seen) AND cardinality(c.seen)<21
                       ) SELECT DISTINCT c.incident FROM chain c JOIN grp.users u ON u.org_unit_id=c.org_unit_id
                       JOIN grp.user_type t ON t.user_type_id=u.user_type_id JOIN grp.roles r ON r.role_id=u.role_id
                       JOIN grp.departments d ON d.department_id=u.department_id
                       WHERE t.type_code='GOVT_EMP' AND t.is_active IS TRUE AND u.is_active IS TRUE
                         AND u.is_verified IS TRUE AND u.employment_status='ACTIVE' AND u.availability_status='AVAILABLE'
                         AND r.is_active IS TRUE AND d.is_active IS TRUE ORDER BY c.incident LIMIT 1"""
                )
                location = cur.fetchone()
                if not location:
                    print(f"Synthetic {label} smoke: no covered reference location", flush=True)
                    return 1
                label_id = marker or uuid4()
                cur = conn.execute(
                    """INSERT INTO grp.users (user_type_id,first_name,display_name,org_unit_id,is_active,is_verified)
                       SELECT user_type_id,'Synthetic Stage2',%s,%s,true,true FROM grp.user_type
                       WHERE type_code='CITIZEN' RETURNING user_id""",
                    (f"Synthetic Stage2 {label_id}", location["incident"]),
                )
                user_id = cur.fetchone()["user_id"]
                conn.execute(
                    """INSERT INTO grp.auth_sessions (session_id,user_id,token_digest,authentication_method,created_at,expires_at)
                       VALUES (%s,%s,%s,'OTP',clock_timestamp(),clock_timestamp()+interval '1 hour')""",
                    (uuid4(), user_id, token_hash),
                )
        with TestClient(app) as client:
            client.cookies.set("grp_session", token)
            payload = {
                "idempotency_key": str(uuid4()),
                "input_mode": "VOICE" if audio else "TEXT",
                "language": "te" if telugu or fixture.startswith("road_te_") else "en",
                "source_channel": "WEB",
                "external_ai_consent": True,
            }
            if audio:
                payload.update(
                    audio_base64=base64.b64encode(audio).decode("ascii"), audio_format=audio_format
                )
            else:
                payload["description"] = SYNTHETIC_TEXT[fixture]
            response = client.post("/api/v1/grievances", json=payload)
            if response.status_code != 200 or not response.json().get("created"):
                print(
                    f"Synthetic {label} smoke: submission failed with HTTP {response.status_code}",
                    flush=True,
                )
                return 1
            ticket_id = response.json()["ticket_id"]
            with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
                with conn.transaction():
                    cur = conn.execute(
                        """SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s AND initiated_by_user_id=%s
                           AND status='PENDING' FOR UPDATE""",
                        (ticket_id, user_id),
                    )
                    row = cur.fetchone()
                    if not row:
                        print(f"Synthetic {label} smoke: pending run unavailable", flush=True)
                        return 1
                    policy = SyntheticFixturePolicy(
                        base64.b64decode(
                            config.identity_binding_hmac_key.get_secret_value(), altchars=b"-_"
                        )
                    )
                    signature = policy.issue_marker(row["run_id"], ticket_id, user_id, fixture)
                    conn.execute(
                        "UPDATE grp.ai_runs SET input_data=%s WHERE run_id=%s",
                        (
                            Jsonb(
                                {
                                    "synthetic_fixture": {
                                        "fixture_id": fixture,
                                        "signature": signature,
                                    }
                                }
                            ),
                            row["run_id"],
                        ),
                    )
            print(f"Synthetic {label} smoke: ticket {ticket_id} registered; processing", flush=True)
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                time.sleep(5)
                response = client.get(f"/api/v1/grievances/{ticket_id}")
                if response.status_code != 200:
                    print(f"Synthetic {label} smoke: citizen read unavailable", flush=True)
                    return 1
                data = response.json()
                if data["processing_status"] == "COMPLETED":
                    if ambiguous or fixture == "road_te_short_alt":
                        unresolved = (
                            data.get("routing_state") == "PENDING"
                            and data.get("routing_reason") == "LOCATION_UNRESOLVED"
                            and not data.get("officer_name")
                        )
                        print(
                            f"Synthetic {label} smoke: correctly unresolved"
                            if unresolved
                            else f"Synthetic {label} smoke: unexpected routing outcome",
                            flush=True,
                        )
                        return 0 if unresolved else 1
                    assigned = data.get("routing_state") == "ASSIGNED" and bool(
                        data.get("officer_name")
                    )
                    print(
                        f"Synthetic {label} smoke: completed with persisted assignment"
                        if assigned
                        else f"Synthetic {label} smoke: completed without assignment",
                        flush=True,
                    )
                    return 0 if assigned else 1
                if data["processing_status"] == "FAILED":
                    print(f"Synthetic {label} smoke: processing failed", flush=True)
                    return 1
            print(
                f"Synthetic {label} smoke: processing did not finish within the test window",
                flush=True,
            )
            return 1
    finally:
        if user_id is not None:
            with psycopg.connect(config.psycopg_database_url) as conn:
                if ticket_id is None:
                    conn.execute(
                        "DELETE FROM grp.auth_sessions WHERE token_digest=%s AND user_id=%s",
                        (token_hash, user_id),
                    )
                    conn.execute(
                        "DELETE FROM grp.users WHERE user_id=%s AND NOT EXISTS (SELECT 1 FROM grp.tickets WHERE created_by_user_id=%s)",
                        (user_id, user_id),
                    )
                else:
                    conn.execute(
                        "UPDATE grp.auth_sessions SET revoked_at=clock_timestamp() WHERE token_digest=%s AND revoked_at IS NULL",
                        (token_hash,),
                    )


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        parser = argparse.ArgumentParser()
        parser.add_argument("--audio", type=Path)
        parser.add_argument("--marker", type=UUID)
        parser.add_argument("--telugu", action="store_true")
        parser.add_argument("--location-typo", action="store_true")
        parser.add_argument("--ambiguous", action="store_true")
        parser.add_argument("--telugu-location", action="store_true")
        parser.add_argument("--missing-location", action="store_true")
        parser.add_argument("--road", action="store_true")
        parser.add_argument(
            "--case",
            choices=[
                "waste_guntur_en",
                "housing_guntur_en",
                "employment_guntur_en",
                "tax_guntur_en",
                "administration_guntur_en",
            ],
        )
        args = parser.parse_args()
        if (
            sum(
                bool(value)
                for value in (
                    args.audio,
                    args.telugu,
                    args.location_typo,
                    args.ambiguous,
                    args.telugu_location,
                    args.missing_location,
                    args.road,
                    args.case,
                )
            )
            > 1
        ):
            parser.error("Choose only one synthetic fixture")
        raise SystemExit(
            main(
                args.audio,
                args.marker,
                args.telugu,
                args.location_typo,
                args.ambiguous,
                args.telugu_location,
                args.missing_location,
                args.road,
                args.case,
            )
        )
    except Exception:
        print("Synthetic text smoke: local execution unavailable", flush=True)
        raise SystemExit(1) from None
