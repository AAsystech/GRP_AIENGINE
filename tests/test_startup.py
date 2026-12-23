"""The retired worker must never consume jobs outside the serving application."""

import pytest
from pathlib import Path
from fastapi.testclient import TestClient

from grp_app.main import app
from grp_app.runtime.checkpoints import CheckpointFactory
from grp_app.providers.otp import OTPProvider


def test_standalone_worker_entry_point_is_absent():
    root = Path(__file__).resolve().parents[1] / "grp_app" / "workers"
    assert not (root / "grievance_worker.py").exists()
    assert not (root / "__init__.py").exists()


def test_serving_lifespan_provides_checkpoint_factory():
    with TestClient(app) as client:
        assert isinstance(client.app.state.checkpoints, CheckpointFactory)
        assert client.app.state.checkpoints.pool is client.app.state.db_pool
        assert isinstance(client.app.state.otp_provider, OTPProvider)
        assert not hasattr(client.app.state, "msg91")


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/staff/availability",
        "/api/v1/staff/cases/1/start-work",
        "/api/v1/staff/cases/1/action-plans/1/review",
        "/api/v1/staff/cases/1/comments",
        "/api/v1/ai/speech",
        "/api/v1/ai/intake/understanding",
        "/api/v1/ai/intake/voice",
        "/api/v1/grievances/1/location",
        "/api/v1/dev/openrouter/synthetic-smoke",
        "/api/v1/admin/citizens",
        "/api/v1/admin/staff",
        "/api/v1/identity/staff-verification/challenges",
        "/api/v1/identity/staff-verification/verify",
        "/api/v1/identity/provisioned-citizen/challenges",
        "/api/v1/identity/provisioned-citizen/verify",
    ],
)
def test_deferred_write_and_speech_routes_are_not_exposed(path):
    with TestClient(app) as client:
        assert client.post(path, json={}).status_code == 404


def test_deferred_admin_options_are_not_exposed():
    with TestClient(app) as client:
        assert client.get("/api/v1/admin/staff/options").status_code == 404
        assert client.get("/api/v1/identity/messages").status_code == 404
        assert client.get("/api/v1/runtime/status").status_code == 404


def test_retired_intake_route_never_echoes_submission():
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/ai/intake/understanding", json={"text": "Sensitive fictional detail"}
        )
        assert response.status_code == 404
        assert "Sensitive fictional detail" not in response.text
