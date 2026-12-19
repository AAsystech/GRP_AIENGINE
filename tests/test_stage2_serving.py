"""Opt-in local PostgreSQL test of the serving submission path."""

import asyncio
import base64
import io
import os
import secrets
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from unittest.mock import AsyncMock, patch

import psycopg
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from grp_app.config import AppConfig
from grp_app.identity_contracts import session_digest
from grp_app.main import app
from grp_app.storage.local import LocalStorage


@pytest.mark.skipif(os.getenv("GRP_STAGE2_SERVING_TEST") != "1", reason="local DB test not enabled")
def test_serving_submissions_commit_and_are_idempotent(tmp_path):
    config = AppConfig()
    token = secrets.token_urlsafe(32)
    key = base64.b64decode(config.identity_session_hmac_key.get_secret_value(), altchars=b"-_")
    token_hash = session_digest(token, key)
    other_token = secrets.token_urlsafe(32)
    other_hash = session_digest(other_token, key)
    employee_token = secrets.token_urlsafe(32)
    employee_hash = session_digest(employee_token, key)
    marker = f"stage2-synthetic-{uuid4()}"
    other_marker = f"stage2-synthetic-{uuid4()}"
    employee_marker = f"stage2-synthetic-{uuid4()}"
    submission_key = uuid4()
    audio_key = uuid4()
    parallel_key = uuid4()
    try:
        db = psycopg.connect(config.psycopg_database_url)
    except psycopg.Error:
        pytest.fail("Unable to connect to the local test database", pytrace=False)
    user_id = None
    other_id = None
    employee_id = None
    original_policy = asyncio.get_event_loop_policy()
    try:
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        with db.transaction():
            user_id = db.execute(
                """INSERT INTO grp.users (user_type_id, display_name, is_active, is_verified)
                   SELECT user_type_id, %s, true, true FROM grp.user_type WHERE type_code = 'CITIZEN'
                   RETURNING user_id""",
                (marker,),
            ).fetchone()[0]
            db.execute(
                """INSERT INTO grp.auth_sessions
                   (session_id, user_id, token_digest, authentication_method, created_at, expires_at)
                   VALUES (%s, %s, %s, 'OTP', now(), now() + interval '1 hour')""",
                (uuid4(), user_id, token_hash),
            )
            other_id = db.execute(
                """INSERT INTO grp.users (user_type_id, display_name, is_active, is_verified)
                   SELECT user_type_id, %s, true, true FROM grp.user_type WHERE type_code = 'CITIZEN'
                   RETURNING user_id""",
                (other_marker,),
            ).fetchone()[0]
            db.execute(
                """INSERT INTO grp.auth_sessions
                   (session_id, user_id, token_digest, authentication_method, created_at, expires_at)
                   VALUES (%s, %s, %s, 'OTP', now(), now() + interval '1 hour')""",
                (uuid4(), other_id, other_hash),
            )
            employee_id = db.execute(
                """INSERT INTO grp.users (user_type_id, role_id, department_id, display_name,
                                          first_name, last_name, preferred_language, is_active,
                                          is_verified, employment_status, availability_status)
                   SELECT u.user_type_id, u.role_id, u.department_id, %s, 'Synthetic', 'Employee',
                          'en', true, true, 'ACTIVE', 'AVAILABLE'
                   FROM grp.users u JOIN grp.user_type t ON t.user_type_id=u.user_type_id
                   WHERE t.type_code='GOVT_EMP' AND u.is_active IS TRUE LIMIT 1 RETURNING user_id""",
                (employee_marker,),
            ).fetchone()[0]
            db.execute(
                """INSERT INTO grp.auth_sessions
                   (session_id, user_id, token_digest, authentication_method, created_at, expires_at)
                   VALUES (%s, %s, %s, 'OTP', now(), now() + interval '1 hour')""",
                (uuid4(), employee_id, employee_hash),
            )
        payload = {
            "idempotency_key": str(submission_key),
            "input_mode": "TEXT",
            "description": "Synthetic road surface report",
            "language": "en",
            "source_channel": "WEB",
        }
        with TestClient(app) as client:
            app.state.file_storage = LocalStorage(tmp_path / "private")
            assert client.get("/health/ready").status_code == 200
            assert client.post("/api/v1/admin/bootstrap", json={}).status_code == 404
            assert client.post("/api/v1/runtime/workflow", json={}).status_code == 404
            assert client.post("/api/v1/grievances", json=payload).status_code == 401
            client.cookies.set("grp_session", token)
            assert client.get("/api/v1/staff/dashboard").status_code == 401
            profile = client.get("/api/v1/identity/me")
            assert profile.status_code == 200 and profile.json()["email_verified"] is False
            assert (
                client.post("/api/v1/identity/language", json={"language": "te"}).status_code == 200
            )
            assert client.get("/api/v1/identity/me").json()["preferred_language"] == "te"
            provider = app.state.worker.executor.registry.provider
            with patch.object(provider, "_key", ""):
                first = client.post("/api/v1/grievances", json=payload)
            assert first.status_code == 200
            retry = client.post("/api/v1/grievances", json=payload)
            assert retry.status_code == 200
            assert first.json()["ticket_id"] == retry.json()["ticket_id"]
            assert first.json()["created"] and not retry.json()["created"]
            concurrent_payload = payload | {"idempotency_key": str(parallel_key)}
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(
                    executor.map(
                        lambda _: client.post("/api/v1/grievances", json=concurrent_payload),
                        range(2),
                    )
                )
            assert all(result.status_code == 200 for result in results)
            assert len({result.json()["ticket_id"] for result in results}) == 1
            assert results[0].json()["ticket_id"] != first.json()["ticket_id"]
            assert sum(result.json()["created"] for result in results) == 1
            ticket_id = first.json()["ticket_id"]
            with db.transaction():
                unrelated_run_id = uuid4()
                db.execute(
                    """INSERT INTO grp.ai_runs (run_id,thread_id,ticket_id,initiated_by_user_id,
                           workflow_name,status,attempt_count,created_at,updated_at)
                       VALUES (%s,%s,%s,%s,'synthetic_other','COMPLETED',1,
                               clock_timestamp()+interval '1 second',clock_timestamp())""",
                    (unrelated_run_id, str(unrelated_run_id), ticket_id, user_id),
                )
            detail = client.get(f"/api/v1/grievances/{ticket_id}")
            assert detail.status_code == 200 and detail.json()["processing_status"] == "PENDING"
            with db.transaction():
                db.execute("DELETE FROM grp.ai_runs WHERE run_id=%s", (unrelated_run_id,))
            assert any(
                ticket["ticket_id"] == ticket_id
                for ticket in client.get("/api/v1/grievances").json()
            )
            conflict = client.post("/api/v1/grievances", json=payload | {"description": "Changed"})
            assert conflict.status_code == 409
            stream = io.BytesIO()
            with wave.open(stream, "wb") as recording:
                recording.setnchannels(1)
                recording.setsampwidth(2)
                recording.setframerate(8000)
                recording.writeframes(b"\x00\x00" * 8000)
            audio_bytes = stream.getvalue()
            pdf_stream = io.BytesIO()
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.write(pdf_stream)
            evidence_bytes = pdf_stream.getvalue()
            evidence_upload = {
                "file_name": "synthetic.pdf",
                "content_type": "application/pdf",
                "content_base64": base64.b64encode(evidence_bytes).decode(),
            }
            audio_payload = {
                "idempotency_key": str(audio_key),
                "input_mode": "VOICE",
                "audio_base64": base64.b64encode(audio_bytes).decode(),
                "audio_format": "wav",
                "language": "en",
                "source_channel": "WEB",
                "attachment": evidence_upload,
            }
            with ThreadPoolExecutor(max_workers=2) as executor:
                audio_results = list(
                    executor.map(
                        lambda _: client.post("/api/v1/grievances", json=audio_payload), range(2)
                    )
                )
            assert all(result.status_code == 200 for result in audio_results)
            assert sum(result.json()["created"] for result in audio_results) == 1
            assert len({result.json()["ticket_id"] for result in audio_results}) == 1
            audio_ticket_id = audio_results[0].json()["ticket_id"]
            audio_conflict = client.post(
                "/api/v1/grievances", json=audio_payload | {"language": "te"}
            )
            assert audio_conflict.status_code == 409
            with db.transaction():
                attachment_id = db.execute(
                    "SELECT attachment_id FROM grp.ticket_attachments WHERE ticket_id=%s AND attachment_type='AUDIO'",
                    (audio_ticket_id,),
                ).fetchone()[0]
                evidence_id = db.execute(
                    "SELECT attachment_id FROM grp.ticket_attachments WHERE ticket_id=%s AND attachment_type='EVIDENCE'",
                    (audio_ticket_id,),
                ).fetchone()[0]
                internal_id = db.execute(
                    """INSERT INTO grp.ticket_attachments
                       (ticket_id,file_name,file_type,file_size,file_url,attachment_type,uploaded_by_user_id,visibility,created_at)
                       SELECT ticket_id,file_name,file_type,file_size,file_url,attachment_type,uploaded_by_user_id,'INTERNAL',now()
                       FROM grp.ticket_attachments WHERE attachment_id=%s RETURNING attachment_id""",
                    (evidence_id,),
                ).fetchone()[0]
            attachment_url = f"/api/v1/grievances/{audio_ticket_id}/attachments/{attachment_id}"
            internal_url = f"/api/v1/grievances/{audio_ticket_id}/attachments/{internal_id}"
            assert client.get(attachment_url).content == audio_bytes
            assert client.get(internal_url).status_code == 404
            assert (
                client.get(
                    f"/api/v1/grievances/{audio_ticket_id}/attachments/{evidence_id}"
                ).content
                == evidence_bytes
            )
            standalone = client.post(
                f"/api/v1/grievances/{ticket_id}/attachments", json=evidence_upload
            )
            assert standalone.status_code == 200
            assert (
                client.get(
                    f"/api/v1/grievances/{ticket_id}/attachments/{standalone.json()['attachment_id']}"
                ).content
                == evidence_bytes
            )
            assert (
                client.post(
                    f"/api/v1/grievances/{ticket_id}/attachments",
                    json=evidence_upload | {"file_name": "../bad.pdf"},
                ).status_code
                == 422
            )
            assert len(list((tmp_path / "private" / "audio").iterdir())) == 1
            with patch(
                "grp_app.services.grievances.register_submission", new_callable=AsyncMock
            ) as register:
                register.side_effect = RuntimeError("injected failure")
                failed = client.post(
                    "/api/v1/grievances", json=audio_payload | {"idempotency_key": str(uuid4())}
                )
                assert failed.status_code == 503
            assert len(list((tmp_path / "private" / "audio").iterdir())) == 1
            assert len(list((tmp_path / "private" / "attachments").iterdir())) == 2
            with db.transaction():
                db.execute("UPDATE grp.users SET is_verified=false WHERE user_id=%s", (user_id,))
            assert client.get("/api/v1/grievances").status_code == 401
            with db.transaction():
                db.execute("UPDATE grp.users SET is_verified=true WHERE user_id=%s", (user_id,))
                db.execute(
                    "UPDATE grp.tickets SET current_status='IN_PROGRESS', routing_status='ASSIGNED' WHERE ticket_id=%s AND created_by_user_id=%s",
                    (ticket_id, user_id),
                )
            actual_retry = client.post("/api/v1/grievances", json=payload)
            assert actual_retry.json()["status"] == "IN_PROGRESS"
            assert actual_retry.json()["routing_state"] == "ASSIGNED"
            client.cookies.set("grp_session", other_token)
            assert client.get(f"/api/v1/grievances/{ticket_id}").status_code == 404
            assert client.get(attachment_url).status_code == 404
            assert client.post("/api/v1/identity/logout").status_code == 200
            client.cookies.set("grp_session", other_token)
            assert client.get("/api/v1/identity/me").status_code == 401
            with db.transaction():
                db.execute(
                    """INSERT INTO grp.ticket_assignments (ticket_id, assigned_to_user_id,
                                                           department_id, role_id, assigned_at)
                       SELECT %s, user_id, department_id, role_id, now() FROM grp.users WHERE user_id=%s""",
                    (ticket_id, employee_id),
                )
                db.execute(
                    """INSERT INTO grp.ticket_assignments (ticket_id, assigned_to_user_id,
                                                           department_id, role_id, assigned_at)
                       SELECT %s, user_id, department_id, role_id, now() FROM grp.users WHERE user_id=%s""",
                    (audio_ticket_id, employee_id),
                )
            client.cookies.set("grp_session", employee_token)
            assert client.get("/api/v1/grievances").status_code == 401
            staff = client.get("/api/v1/staff/dashboard")
            assert staff.status_code == 200
            assert any(item["ticket_id"] == ticket_id for item in staff.json()["work_queue"])
            assert client.get(f"/api/v1/staff/cases/{ticket_id}").status_code == 200
            assert client.get(f"/api/v1/staff/cases/{ticket_id + 99999999}").status_code == 404
            assert client.get(attachment_url).content == audio_bytes
            assert client.get(internal_url).status_code == 404
            with db.transaction():
                db.execute(
                    "UPDATE grp.ticket_assignments SET unassigned_at=now() WHERE ticket_id=%s AND assigned_to_user_id=%s",
                    (audio_ticket_id, employee_id),
                )
            assert client.get(attachment_url).status_code == 404
        with db.transaction():
            row = db.execute(
                """SELECT t.ticket_id,
                          (SELECT count(*) FROM grp.ai_runs r WHERE r.ticket_id=t.ticket_id),
                          (SELECT count(*) FROM grp.ticket_activity a WHERE a.ticket_id=t.ticket_id)
                   FROM grp.tickets t WHERE t.created_by_user_id=%s AND t.idempotency_key=%s""",
                (user_id, submission_key),
            ).fetchone()
            assert row and row[1:] == (1, 2)
    finally:
        asyncio.set_event_loop_policy(original_policy)
        if user_id is not None:
            # Scope cleanup to the generated account and idempotency key only.
            with db.transaction():
                owned = db.execute(
                    "SELECT user_id FROM grp.users WHERE user_id=%s AND display_name=%s",
                    (user_id, marker),
                ).fetchone()
                if owned:
                    db.execute(
                        """DELETE FROM grp.ticket_assignments WHERE ticket_id IN
                           (SELECT ticket_id FROM grp.tickets WHERE created_by_user_id=%s AND idempotency_key IN (%s,%s,%s))
                           AND assigned_to_user_id=%s""",
                        (user_id, submission_key, audio_key, parallel_key, employee_id),
                    )
                    db.execute(
                        """DELETE FROM grp.ai_runs WHERE ticket_id IN
                           (SELECT ticket_id FROM grp.tickets WHERE created_by_user_id=%s AND idempotency_key IN (%s,%s,%s))""",
                        (user_id, submission_key, audio_key, parallel_key),
                    )
                    db.execute(
                        """DELETE FROM grp.ticket_activity WHERE ticket_id IN
                           (SELECT ticket_id FROM grp.tickets WHERE created_by_user_id=%s AND idempotency_key IN (%s,%s,%s))""",
                        (user_id, submission_key, audio_key, parallel_key),
                    )
                    db.execute(
                        """DELETE FROM grp.ticket_attachments WHERE ticket_id IN
                           (SELECT ticket_id FROM grp.tickets WHERE created_by_user_id=%s AND idempotency_key IN (%s,%s,%s))""",
                        (user_id, submission_key, audio_key, parallel_key),
                    )
                    db.execute(
                        "DELETE FROM grp.tickets WHERE created_by_user_id=%s AND idempotency_key IN (%s,%s,%s)",
                        (user_id, submission_key, audio_key, parallel_key),
                    )
                    db.execute(
                        "DELETE FROM grp.auth_sessions WHERE user_id=%s AND token_digest=%s",
                        (user_id, token_hash),
                    )
                    db.execute(
                        "DELETE FROM grp.users WHERE user_id=%s AND display_name=%s",
                        (user_id, marker),
                    )
        if other_id is not None:
            with db.transaction():
                db.execute(
                    "DELETE FROM grp.auth_sessions WHERE user_id=%s AND token_digest=%s",
                    (other_id, other_hash),
                )
                db.execute(
                    "DELETE FROM grp.users WHERE user_id=%s AND display_name=%s",
                    (other_id, other_marker),
                )
        if employee_id is not None:
            with db.transaction():
                db.execute(
                    "DELETE FROM grp.auth_sessions WHERE user_id=%s AND token_digest=%s",
                    (employee_id, employee_hash),
                )
                db.execute(
                    "DELETE FROM grp.users WHERE user_id=%s AND display_name=%s",
                    (employee_id, employee_marker),
                )
        db.close()
