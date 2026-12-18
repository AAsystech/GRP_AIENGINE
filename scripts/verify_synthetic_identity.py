"""Commit and verify a labeled synthetic identity using an injected local provider."""

import asyncio
import argparse
import base64
import hashlib
import os
from pathlib import Path
import secrets
import sys
import time
from uuid import uuid4

# This isolated process must never send OTPs. AI is enabled only for the explicit fixture mode.
os.environ["MSG91_AUTH_KEY"] = ""
os.environ["MSG91_WIDGET_ID"] = ""
if "--grievance" not in sys.argv:
    os.environ["OPENROUTER_API_KEY"] = ""

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402

from grp_app.config import AppConfig  # noqa: E402
from grp_app.main import app  # noqa: E402
from grp_app.providers.msg91 import Msg91Error  # noqa: E402
from grp_app.providers.openrouter import (  # noqa: E402
    SYNTHETIC_GUNTUR_AUDIO_SHA256,
    SYNTHETIC_TEXT,
    SyntheticFixturePolicy,
)


class SyntheticProvider:
    configured = True

    def __init__(self):
        self.references = {}

    async def send(self, contact):
        reference = uuid4().hex
        self.references[reference] = contact
        return reference

    async def verify(self, reference, otp, expected_contact):
        if otp != "123456" or self.references.get(reference) != expected_contact:
            raise Msg91Error("Synthetic verification rejected")


def require(condition, category):
    if not condition:
        raise RuntimeError(category)


def main(grievance=False, audio_path=None):
    config = AppConfig()
    require(config.app_env == "development", "development environment unavailable")
    if grievance:
        require(
            bool(config.openrouter_api_key.get_secret_value().strip()), "AI provider unavailable"
        )
    audio = None
    if audio_path is not None:
        require(grievance, "audio requires grievance mode")
        require(audio_path.stat().st_size <= 10_000_000, "synthetic audio unavailable")
        audio = audio_path.read_bytes()
        require(
            hashlib.sha256(audio).hexdigest() == SYNTHETIC_GUNTUR_AUDIO_SHA256,
            "synthetic audio unavailable",
        )
    synthetic_email = f"stage2-synthetic-{uuid4().hex}@example.invalid"
    user_id = None
    try:
        with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
            country_rows = conn.execute(
                "SELECT country_id FROM grp.countries WHERE is_active IS TRUE AND is_service_country IS TRUE"
            ).fetchall()
            require(len(country_rows) == 1, "service geography unavailable")
            geo = conn.execute(
                """SELECT s.org_unit_id AS state,d.org_unit_id AS district,m.org_unit_id AS subdistrict,
                          l.org_unit_id AS localbody
                   FROM grp.org_units v JOIN grp.org_units l ON l.org_unit_id=v.parent_org_unit_id
                   JOIN grp.org_units m ON m.org_unit_id=l.parent_org_unit_id
                   JOIN grp.org_units d ON d.org_unit_id=m.parent_org_unit_id
                   JOIN grp.org_units s ON s.org_unit_id=d.parent_org_unit_id
                   WHERE v.org_type='VILLAGE' AND v.is_active AND l.is_active
                     AND m.is_active AND d.is_active AND s.is_active
                   ORDER BY l.org_unit_id LIMIT 1"""
            ).fetchone()
            require(geo is not None, "reference geography unavailable")
            # NANP 202-555-0100 through 0199 are reserved for fictional use.
            candidates = [f"+120255501{i:02d}" for i in range(100)]
            secrets.SystemRandom().shuffle(candidates)
            phone = next(
                (
                    candidate
                    for candidate in candidates
                    if not conn.execute(
                        "SELECT 1 FROM grp.users WHERE phone=%s LIMIT 1", (candidate,)
                    ).fetchone()
                ),
                None,
            )
            require(phone is not None, "synthetic contact space unavailable")

        profile = {
            "first_name": "Synthetic",
            "last_name": "StageTwo",
            "mobile": phone,
            "email": synthetic_email,
            "country_id": country_rows[0]["country_id"],
            "state_area_id": geo["state"],
            "district_area_id": geo["district"],
            "sub_district_area_id": geo["subdistrict"],
            "local_body_area_id": geo["localbody"],
            "city_area_id": None,
            "address_line1": "Synthetic test address",
            "address_line2": None,
            "postal_code": "000000",
            "language": "en",
        }
        with TestClient(app) as client:
            original = app.state.msg91
            app.state.msg91 = SyntheticProvider()
            try:
                started = client.post("/api/v1/identity/registration/challenges", json=profile)
                require(started.status_code == 200, "registration challenge failed")
                registered = client.post(
                    "/api/v1/identity/registration/verify",
                    json={
                        "challenge_id": started.json()["challenge_id"],
                        "profile": profile,
                        "otp": "123456",
                    },
                )
                require(
                    registered.status_code == 200 and not client.cookies.get("grp_session"),
                    "registration failed",
                )
                with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
                    row = conn.execute(
                        "SELECT user_id,is_verified FROM grp.users WHERE phone=%s AND email=%s",
                        (phone, synthetic_email),
                    ).fetchone()
                    require(row is not None and row["is_verified"], "committed citizen unavailable")
                    user_id = row["user_id"]
                    sessions = conn.execute(
                        "SELECT count(*) AS n FROM grp.auth_sessions WHERE user_id=%s", (user_id,)
                    ).fetchone()["n"]
                    require(sessions == 0, "registration unexpectedly created a session")

                challenge = client.post(
                    "/api/v1/identity/login/challenges", json={"contact": phone}
                )
                require(challenge.status_code == 200, "login challenge failed")
                login = client.post(
                    "/api/v1/identity/login/verify",
                    json={
                        "challenge_id": challenge.json()["challenge_id"],
                        "contact": phone,
                        "otp": "123456",
                    },
                )
                require(
                    login.status_code == 200 and login.json().get("landing") == "citizen",
                    "login failed",
                )
                link = client.post("/api/v1/identity/email/challenges")
                require(link.status_code == 200, "email challenge failed")
                verified = client.post(
                    "/api/v1/identity/email/verify",
                    json={"challenge_id": link.json()["challenge_id"], "otp": "123456"},
                )
                require(verified.status_code == 200, "email verification failed")
                require(
                    client.get("/api/v1/identity/me").json().get("email_verified") is True,
                    "email binding unavailable",
                )
                require(client.post("/api/v1/identity/logout").status_code == 200, "logout failed")
                email_challenge = client.post(
                    "/api/v1/identity/login/challenges", json={"contact": synthetic_email}
                )
                require(email_challenge.status_code == 200, "email login challenge failed")
                email_login = client.post(
                    "/api/v1/identity/login/verify",
                    json={
                        "challenge_id": email_challenge.json()["challenge_id"],
                        "contact": synthetic_email,
                        "otp": "123456",
                    },
                )
                require(email_login.status_code == 200, "email login failed")
                if grievance:
                    payload = {
                        "idempotency_key": str(uuid4()),
                        "input_mode": "VOICE" if audio else "TEXT",
                        "language": "en",
                        "source_channel": "WEB",
                    }
                    if audio:
                        payload.update(
                            audio_base64=base64.b64encode(audio).decode("ascii"), audio_format="wav"
                        )
                    else:
                        payload["description"] = SYNTHETIC_TEXT["water_guntur_en"]
                    submission = client.post(
                        "/api/v1/grievances",
                        json=payload,
                    )
                    require(
                        submission.status_code == 200 and submission.json().get("created"),
                        "synthetic submission failed",
                    )
                    ticket_id = submission.json()["ticket_id"]
                    with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
                        with conn.transaction():
                            run = conn.execute(
                                """SELECT run_id FROM grp.ai_runs WHERE ticket_id=%s
                                   AND initiated_by_user_id=%s AND status='PENDING' FOR UPDATE""",
                                (ticket_id, user_id),
                            ).fetchone()
                            require(run is not None, "synthetic run unavailable")
                            policy = SyntheticFixturePolicy(
                                base64.b64decode(
                                    config.identity_binding_hmac_key.get_secret_value(),
                                    altchars=b"-_",
                                )
                            )
                            signature = policy.issue_marker(
                                run["run_id"], ticket_id, user_id, "water_guntur_en"
                            )
                            conn.execute(
                                "UPDATE grp.ai_runs SET input_data=%s WHERE run_id=%s",
                                (
                                    Jsonb(
                                        {
                                            "synthetic_fixture": {
                                                "fixture_id": "water_guntur_en",
                                                "signature": signature,
                                            }
                                        }
                                    ),
                                    run["run_id"],
                                ),
                            )
                    print(
                        f"Synthetic identity and grievance: ticket {ticket_id} registered; processing",
                        flush=True,
                    )
                    deadline = time.monotonic() + 300
                    while time.monotonic() < deadline:
                        response = client.get(f"/api/v1/grievances/{ticket_id}")
                        require(response.status_code == 200, "synthetic citizen read failed")
                        data = response.json()
                        if data["processing_status"] == "COMPLETED":
                            require(
                                data.get("routing_state") == "ASSIGNED"
                                and bool(data.get("officer_name")),
                                "synthetic assignment unavailable",
                            )
                            break
                        require(
                            data["processing_status"] != "FAILED", "synthetic processing failed"
                        )
                        time.sleep(5)
                    else:
                        raise RuntimeError("synthetic processing timed out")
                    with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
                        evidence = conn.execute(
                            """SELECT (SELECT count(*) FROM grp.ticket_assignments a WHERE a.ticket_id=%s AND a.unassigned_at IS NULL) AS assignments,
                                      (SELECT count(*) FROM grp_audit.audit_events e WHERE e.entity_type='TICKET' AND e.entity_id=%s AND e.action='AI_ROUTING') AS audits,
                                      (SELECT count(DISTINCT agent_name) FROM grp.ai_agent_executions e WHERE e.run_id=%s AND e.status='COMPLETED' AND e.agent_name IN ('grievance_intake','geography','routing_assignment')) AS specialists""",
                            (ticket_id, str(ticket_id), run["run_id"]),
                        ).fetchone()
                        require(
                            evidence["assignments"] == 1
                            and evidence["audits"] == 1
                            and evidence["specialists"] == 3,
                            "synthetic assignment evidence unavailable",
                        )
                    print(
                        "Synthetic identity and grievance: live AI assignment and citizen API verified",
                        flush=True,
                    )
                require(
                    client.post("/api/v1/identity/logout").status_code == 200, "email logout failed"
                )
            finally:
                app.state.msg91 = original

        with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
            rows = conn.execute(
                """SELECT count(*) AS total,count(*) FILTER (WHERE revoked_at IS NOT NULL) AS revoked
                   FROM grp.auth_sessions WHERE user_id=%s AND authentication_method='OTP'""",
                (user_id,),
            ).fetchone()
            actions = conn.execute(
                "SELECT action FROM grp_audit.audit_events WHERE actor_user_id=%s AND action IN ('LOGIN','EMAIL_VERIFIED')",
                (user_id,),
            ).fetchall()
            require(rows["total"] == 2 and rows["revoked"] == 2, "session persistence unavailable")
            require(
                sum(row["action"] == "LOGIN" for row in actions) == 2, "login audits unavailable"
            )
            require(
                any(row["action"] == "EMAIL_VERIFIED" for row in actions), "email audit unavailable"
            )
        print(
            "Synthetic identity: committed registration, separate phone/email login, verified email and revoked sessions confirmed"
        )
        print("Synthetic identity: injected provider only; no live OTP verification claimed")
        return 0
    finally:
        if user_id is not None:
            with psycopg.connect(config.psycopg_database_url) as conn:
                conn.execute(
                    "UPDATE grp.auth_sessions SET revoked_at=clock_timestamp() WHERE user_id=%s AND revoked_at IS NULL",
                    (user_id,),
                )


if __name__ == "__main__":
    try:
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        parser = argparse.ArgumentParser()
        parser.add_argument("--grievance", action="store_true")
        parser.add_argument("--audio", type=Path)
        args = parser.parse_args()
        raise SystemExit(main(args.grievance, args.audio))
    except RuntimeError as exc:
        allowed = {
            "development environment unavailable",
            "service geography unavailable",
            "reference geography unavailable",
            "synthetic contact space unavailable",
            "registration challenge failed",
            "registration failed",
            "committed citizen unavailable",
            "registration unexpectedly created a session",
            "login challenge failed",
            "login failed",
            "email challenge failed",
            "email verification failed",
            "email binding unavailable",
            "logout failed",
            "email login challenge failed",
            "email login failed",
            "email logout failed",
            "session persistence unavailable",
            "login audits unavailable",
            "email audit unavailable",
            "AI provider unavailable",
            "audio requires grievance mode",
            "synthetic audio unavailable",
            "synthetic submission failed",
            "synthetic run unavailable",
            "synthetic citizen read failed",
            "synthetic assignment unavailable",
            "synthetic processing failed",
            "synthetic processing timed out",
            "synthetic assignment evidence unavailable",
        }
        print(
            "Synthetic identity: "
            + (str(exc) if str(exc) in allowed else "verification unavailable")
        )
        raise SystemExit(1) from None
    except Exception:
        print("Synthetic identity: verification unavailable")
        raise SystemExit(1) from None
