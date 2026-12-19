import asyncio
import os
import subprocess
import sys
import uuid
from unittest.mock import AsyncMock, MagicMock

from fastapi.testclient import TestClient
from fastapi import HTTPException

import pytest

from grp_app.db.connection import check_schema, create_pool, validate_database_url
from grp_app.main import app
from grp_app.api.schemas import (
    GrievanceAttachmentUpload,
    GrievanceSubmitRequest,
    _decode_attachment,
    _decode_voice_input,
)


def test_liveness():
    with TestClient(app) as client:
        assert client.get("/health/live").json() == {"status": "alive"}


def test_grievance_attachment_validation_and_repr_are_safe():
    encoded = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j9z0AAAAASUVORK5CYII="
    payload = GrievanceAttachmentUpload(
        file_name="synthetic.png", content_type="image/png", content_base64=encoded
    )
    content, digest = _decode_attachment(payload)
    assert content.startswith(b"\x89PNG\r\n\x1a\n")
    assert digest.hex() == "300c37bff98beb89a137c551d2ed6884db314998944fe9c1d8d58e195a95d8c0"
    assert encoded not in repr(payload)

    mismatched = GrievanceAttachmentUpload(
        file_name="synthetic.png", content_type="image/png", content_base64="JVBERi0xLjQ="
    )
    with pytest.raises(HTTPException) as error:
        _decode_attachment(mismatched)
    assert getattr(error.value, "status_code", None) == 422


def test_single_submit_contract_accepts_text_or_original_voice_recording():
    from pydantic import ValidationError

    common = {"idempotency_key": str(uuid.uuid4()), "language": "en", "source_channel": "WEB"}
    text = GrievanceSubmitRequest(
        **common, input_mode="TEXT", description="A blocked drainage grate."
    )
    assert _decode_voice_input(text) is None

    encoded = "ZmljdGlvbmFsLWF1ZGlv"
    voice = GrievanceSubmitRequest(
        **common,
        input_mode="VOICE",
        audio_base64=encoded,
        audio_format="webm",
        external_ai_consent=True,
    )
    content, media_type = _decode_voice_input(voice) or (b"", "")
    assert content == b"fictional-audio"
    assert media_type == "audio/webm"
    assert encoded not in repr(voice)

    with pytest.raises(ValidationError):
        GrievanceSubmitRequest(
            **common,
            input_mode="VOICE",
            description="Not allowed with voice",
            audio_base64=encoded,
            audio_format="webm",
        )
    with pytest.raises(ValidationError):
        GrievanceSubmitRequest(
            **common, input_mode="TEXT", audio_base64=encoded, audio_format="webm"
        )
    malformed = GrievanceSubmitRequest(
        **common, input_mode="VOICE", audio_base64="!!!!!!!!", audio_format="webm"
    )
    with pytest.raises(HTTPException) as error:
        _decode_voice_input(malformed)
    assert error.value.status_code == 422


def test_identity_validation_does_not_echo_sensitive_input(monkeypatch):
    monkeypatch.setattr("grp_app.main.audit_invalid_identity_input", AsyncMock())
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/identity/login/verify",
            json={
                "challenge_id": "invalid",
                "contact": "synthetic@example.invalid",
                "otp": "sensitive-code",
            },
        )
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid request"}
    assert "sensitive-code" not in response.text
    assert "synthetic@example.invalid" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_registration_validation_returns_only_safe_field_names():
    payload = {
        "first_name": "Synthetic",
        "last_name": "Citizen",
        "mobile": "private-invalid-number",
        "email": None,
        "country_id": 1,
        "state_area_id": 1,
        "district_area_id": 2,
        "sub_district_area_id": 3,
        "local_body_area_id": 4,
        "city_area_id": 5,
        "address_line1": "Private test address",
        "postal_code": "500001",
        "language": "en",
    }
    with TestClient(app) as client:
        response = client.post("/api/v1/identity/registration/challenges", json=payload)
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid request", "fields": ["mobile"]}
    assert (
        "private-invalid-number" not in response.text
        and "Private test address" not in response.text
    )


def test_invalid_verification_is_audited_without_retaining_input(monkeypatch):
    audit = AsyncMock()
    monkeypatch.setattr("grp_app.main.audit_invalid_identity_input", audit)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/identity/login/verify",
            json={
                "challenge_id": "invalid",
                "contact": "synthetic@example.invalid",
                "otp": "sensitive-code",
            },
        )
    assert response.status_code == 422
    audit.assert_awaited_once()
    assert "sensitive-code" not in str(audit.call_args)


def test_provider_outage_during_login_verification_returns_safe_503_without_session(monkeypatch):
    class UnavailableIdentity:
        def __init__(self, *args):
            pass

        async def verify(self, challenge_id, contact, otp):
            raise RuntimeError("private provider detail")

    monkeypatch.setattr("grp_app.api.auth.LoginService", UnavailableIdentity)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/identity/login/verify",
            json={"challenge_id": str(uuid.uuid4()), "contact": "+919876543210", "otp": "123456"},
        )

    assert response.status_code == 503
    assert response.json() == {"detail": "Unable to complete the request"}
    assert "set-cookie" not in response.headers


def test_identity_provider_failure_returns_safe_correlation_header(monkeypatch):
    class UnavailableIdentity:
        def __init__(self, *args):
            pass

        async def verify(self, challenge_id, contact, otp):
            raise RuntimeError("private provider detail")

    monkeypatch.setattr("grp_app.api.auth.LoginService", UnavailableIdentity)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/identity/login/verify",
            json={"challenge_id": str(uuid.uuid4()), "contact": "+919876543210", "otp": "123456"},
        )

    assert response.status_code == 503
    assert response.json() == {"detail": "Unable to complete the request"}
    assert uuid.UUID(response.headers["x-correlation-id"])
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers


def test_geographic_options_are_database_backed_and_parameterized(monkeypatch):
    lookup = AsyncMock(
        return_value=[
            {"id": 2, "country_id": 1, "parent_id": 10, "kind": "STATE", "label": "Synthetic"}
        ]
    )
    monkeypatch.setattr("grp_app.api.geography.child_areas", lookup)
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/geography/areas", params={"country_id": 1, "parent_id": 10, "language": "te"}
        )
        assert response.status_code == 200
        assert response.json()[0]["id"] == 2
        assert client.get("/api/v1/geography/areas", params={"country_id": -1}).status_code == 422
    assert lookup.await_args.args[1:] == (1, 10)


def test_geographic_database_failure_returns_generic_error(monkeypatch):
    monkeypatch.setattr(
        "grp_app.api.geography.service_countries",
        AsyncMock(side_effect=RuntimeError("sensitive detail")),
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/geography/countries")
    assert response.status_code == 503
    assert "sensitive detail" not in response.text


def test_grievance_validation_never_echoes_private_submission_text():
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/grievances",
            json={
                "idempotency_key": "not-a-uuid",
                "title": "Private synthetic title",
                "description": "Private synthetic complaint body",
                "language": "en",
                "incident_area_id": 3,
                "source_channel": "WEB",
            },
        )
    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid request"}
    assert "Private synthetic" not in response.text


def test_liveness_remains_independent_of_database_readiness(monkeypatch):
    monkeypatch.setattr(
        "grp_app.api.health.check_schema",
        AsyncMock(side_effect=RuntimeError("database unavailable")),
    )
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 503


def test_readiness_fails_safely_without_database(monkeypatch):
    monkeypatch.setattr(
        "grp_app.api.health.check_schema",
        AsyncMock(side_effect=RuntimeError("password should not appear")),
    )
    with TestClient(app) as client:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert "password" not in response.text.lower()


def test_database_readiness_detects_a_real_connection_outage():
    from psycopg_pool import AsyncConnectionPool, PoolTimeout

    async def exercise():
        pool = AsyncConnectionPool(
            "host=127.0.0.1 port=1 dbname=grp_dev user=unavailable password=synthetic",
            min_size=0,
            max_size=1,
            timeout=0.5,
            open=False,
        )
        await pool.open()
        try:
            with pytest.raises(PoolTimeout):
                await check_schema(pool)
        finally:
            await pool.close()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:p@db.example.com/grp",
        "postgresql://u:p@abc.neon.tech/grp",
        "postgresql://u:p@192.168.1.4/grp",
    ],
)
def test_remote_database_urls_are_rejected_before_connecting(url):
    with pytest.raises(ValueError, match="local"):
        create_pool(url)


@pytest.mark.parametrize(
    "query",
    [
        "host=example.com",
        "hostaddr=203.0.113.10",
        "port=5432",
        "dbname=other_db",
        "service=remote",
        "sslmode=disable",
    ],
)
def test_database_query_parameters_are_rejected_before_engine_creation(query, monkeypatch):
    create_engine = MagicMock()
    monkeypatch.setattr("grp_app.db.connection.AsyncConnectionPool", create_engine)
    url = f"postgresql+psycopg://grp_app:p@127.0.0.1:55435/grp_dev?{query}"

    with pytest.raises(ValueError, match="local"):
        create_pool(url)

    create_engine.assert_not_called()


@pytest.mark.parametrize(
    "setting",
    [
        "PGHOST",
        "PGHOSTADDR",
        "PGPORT",
        "PGDATABASE",
        "PGSERVICE",
        "PGSERVICEFILE",
        "PGSYSCONFDIR",
        "PGLOADBALANCEHOSTS",
        "PGTARGETSESSIONATTRS",
    ],
)
def test_postgres_target_environment_overrides_are_rejected_before_engine_creation(
    setting, monkeypatch
):
    create_engine = MagicMock()
    monkeypatch.setattr("grp_app.db.connection.AsyncConnectionPool", create_engine)
    monkeypatch.setenv(setting, "remote.example.com")

    with pytest.raises(ValueError, match="local"):
        create_pool("postgresql+psycopg://grp_app:p@127.0.0.1:55435/grp_dev")

    create_engine.assert_not_called()


def test_loopback_database_urls_are_accepted():
    assert validate_database_url(
        "postgresql+psycopg://grp_app:p%40ss@127.0.0.1:55435/grp_dev"
    ).startswith("postgresql://")


def test_retired_preview_and_submission_validation():
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/intake/preview", json={"text": "Water leak", "language": "en"}
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/v1/runtime/workflow", json={"text": "Road damage", "language": "en"}
            ).status_code
            == 404
        )
        bad = client.post(
            "/api/v1/grievances",
            json={
                "idempotency_key": str(uuid.uuid4()),
                "input_mode": "TEXT",
                "description": "Synthetic private text",
                "language": "invalid",
                "source_channel": "WEB",
            },
        )
        assert bad.status_code == 422 and "Synthetic private text" not in bad.text


def test_readiness_reports_database_after_schema_check(monkeypatch):
    check = AsyncMock()
    monkeypatch.setattr("grp_app.api.health.check_schema", check)
    with TestClient(app) as client:
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "database": "ready"}
    check.assert_awaited_once()


def test_worker_health_does_not_claim_unstarted_worker_is_ready():
    with TestClient(app) as client:
        client.app.state.worker.executor = None
        assert client.get("/health/workers").status_code == 503


def test_malformed_provider_output_is_sanitized():
    import httpx
    from pydantic import BaseModel
    from grp_app.providers.openrouter import AsyncOpenRouter, ProviderFailure
    from scripts.synthetic_fixtures import (
        SYNTHETIC_TEXT,
        SYNTHETIC_SYSTEM,
        SyntheticContext,
        SyntheticFixturePolicy,
    )

    class Output(BaseModel):
        title: str

    class Budget:
        async def consume(self):
            pass

    async def exercise():
        policy = SyntheticFixturePolicy(b"x" * 32)
        run_id = uuid.uuid4()
        context = SyntheticContext(
            run_id,
            1,
            1,
            "water_en",
            policy.issue_marker(run_id, 1, 1, "water_en"),
            SYNTHETIC_TEXT["water_en"],
        )
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json={"choices": [{"message": {"content": "private malformed output"}}]}
                )
            )
        ) as client:
            provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
            with pytest.raises(ProviderFailure) as error:
                await provider.reason(
                    context,
                    [
                        {"role": "system", "content": SYNTHETIC_SYSTEM},
                        {"role": "user", "content": context.source_text},
                    ],
                    Budget(),
                    output_type=Output,
                )
            assert "private malformed output" not in str(error.value)

    asyncio.run(exercise())


def test_development_endpoint_is_not_registered_outside_development():
    env = os.environ.copy()
    env["APP_ENV"] = "production"
    script = (
        "from grp_app.main import app; "
        "paths = [getattr(route, 'path', None) for route in app.routes]; "
        "assert not any(path in paths for path in ['/api/v1/dev/workflow', '/api/v1/dev/openrouter/synthetic-smoke', '/api/v1/runtime/workflow', '/api/v1/intake/preview', '/api/v1/runtime/status'])"
    )
    subprocess.run([sys.executable, "-c", script], check=True, env=env)
