import os
import subprocess
import sys
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

import pytest

from grp_app.database import assert_local_database_url, make_engine, schema_ready
from grp_app.main import app


def test_liveness():
    with TestClient(app) as client:
        assert client.get("/health/live").json() == {"status": "alive"}


def test_identity_validation_does_not_echo_sensitive_input():
    with TestClient(app) as client:
        response = client.post('/api/v1/identity/login/verify', json={
            'challenge_id': 'invalid', 'contact': 'synthetic@example.invalid', 'otp': 'sensitive-code'})
    assert response.status_code == 422
    assert response.json() == {'detail': 'Invalid request'}
    assert 'sensitive-code' not in response.text
    assert 'synthetic@example.invalid' not in response.text
    assert response.headers['cache-control'] == 'no-store'


def test_registration_validation_returns_only_safe_field_names():
    payload = {'first_name': 'Synthetic', 'last_name': 'Citizen', 'mobile': 'private-invalid-number',
               'email': None, 'country_id': 1, 'state_area_id': 1, 'district_area_id': 2,
               'sub_district_area_id': 3, 'local_body_area_id': 4, 'city_area_id': 5,
               'address_line1': 'Private test address', 'postal_code': '500001', 'language': 'en'}
    with TestClient(app) as client:
        response = client.post('/api/v1/identity/registration/challenges', json=payload)
    assert response.status_code == 422
    assert response.json() == {'detail': 'Invalid request', 'fields': ['mobile']}
    assert 'private-invalid-number' not in response.text and 'Private test address' not in response.text


def test_invalid_verification_is_audited_without_retaining_input(monkeypatch):
    audit = MagicMock()
    monkeypatch.setattr('grp_app.main.settings.identity_enabled', True)
    monkeypatch.setattr('grp_app.main.identity_service', lambda: audit)
    with TestClient(app) as client:
        response = client.post('/api/v1/identity/login/verify', json={
            'challenge_id': 'invalid', 'contact': 'synthetic@example.invalid', 'otp': 'sensitive-code'})
    assert response.status_code == 422
    audit._failure.assert_called_once()
    assert audit._failure.call_args.args[1] == 'INVALID'
    assert 'sensitive-code' not in str(audit._failure.call_args)


def test_geographic_options_are_database_backed_and_parameterized(monkeypatch):
    connection = MagicMock()
    connection.execute.return_value.mappings.return_value.all.return_value = [
        {'id': 2, 'country_id': 1, 'parent_id': 10, 'kind': 'STATE', 'label': 'Synthetic'}]
    context = MagicMock()
    context.__enter__.return_value = connection
    db = MagicMock()
    db.connect.return_value = context
    monkeypatch.setattr('grp_app.main.engine', db)
    with TestClient(app) as client:
        response = client.get('/api/v1/geography/areas', params={'country_id': 1, 'parent_id': 10, 'language': 'te'})
        assert response.status_code == 200
        assert response.json()[0]['id'] == 2
        assert client.get('/api/v1/geography/areas', params={'country_id': -1}).status_code == 422
    assert connection.execute.call_args.args[1] == {'country_id': 1, 'parent_id': 10, 'language': 'te'}


def test_geographic_database_failure_returns_generic_error(monkeypatch):
    db = MagicMock()
    db.connect.side_effect = RuntimeError('sensitive detail')
    monkeypatch.setattr('grp_app.main.engine', db)
    with TestClient(app) as client:
        response = client.get('/api/v1/geography/countries')
    assert response.status_code == 503
    assert 'sensitive detail' not in response.text


def test_grievance_validation_never_echoes_private_submission_text():
    with TestClient(app) as client:
        response = client.post('/api/v1/grievances', json={
            'idempotency_key': 'not-a-uuid', 'title': 'Private synthetic title',
            'description': 'Private synthetic complaint body', 'language': 'en',
            'incident_area_id': 3, 'source_channel': 'WEB'})
    assert response.status_code == 422
    assert response.json() == {'detail': 'Invalid request'}
    assert 'Private synthetic' not in response.text


def test_ai_understanding_requires_an_authenticated_session(monkeypatch):
    service = MagicMock()
    from grp_app.citizen_identity import IdentityFailure
    service.profile.side_effect = IdentityFailure('unauthorized')
    monkeypatch.setattr('grp_app.main.identity_service', lambda: service)
    with TestClient(app) as client:
        response = client.post('/api/v1/ai/intake/understanding', json={
            'text': 'Private synthetic complaint text', 'language': 'en'})
    assert response.status_code == 401
    assert 'Private synthetic' not in response.text
    service.profile.assert_called_once()


def test_liveness_remains_independent_of_database_readiness(monkeypatch):
    monkeypatch.setattr("grp_app.main.schema_ready", lambda _: False)
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 503


def test_readiness_fails_safely_without_database(monkeypatch):
    monkeypatch.setattr("grp_app.main.schema_ready", lambda _: False)
    with TestClient(app) as client:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert "password" not in response.text.lower()


def test_database_readiness_detects_a_real_connection_outage():
    engine = make_engine("postgresql+psycopg://unavailable:unavailable@127.0.0.1:1/grp_dev")
    try:
        assert not schema_ready(engine)
    finally:
        engine.dispose()


@pytest.mark.parametrize("url", [
    "postgresql://u:p@db.example.com/grp",
    "postgresql://u:p@abc.neon.tech/grp",
    "postgresql://u:p@192.168.1.4/grp",
])
def test_remote_database_urls_are_rejected_before_connecting(url):
    with pytest.raises(ValueError, match="local PostgreSQL"):
        make_engine(url)


@pytest.mark.parametrize("query", [
    "host=example.com",
    "hostaddr=203.0.113.10",
    "port=5432",
    "dbname=other_db",
    "service=remote",
    "sslmode=disable",
])
def test_database_query_parameters_are_rejected_before_engine_creation(query, monkeypatch):
    create_engine = MagicMock()
    monkeypatch.setattr("grp_app.database.create_engine", create_engine)
    url = f"postgresql+psycopg://u:p@127.0.0.1:5433/grp_dev?{query}"

    with pytest.raises(ValueError, match="local PostgreSQL"):
        make_engine(url)

    create_engine.assert_not_called()


@pytest.mark.parametrize("setting", [
    "PGHOST",
    "PGHOSTADDR",
    "PGPORT",
    "PGDATABASE",
    "PGSERVICE",
    "PGSERVICEFILE",
    "PGSYSCONFDIR",
    "PGLOADBALANCEHOSTS",
    "PGTARGETSESSIONATTRS",
])
def test_postgres_target_environment_overrides_are_rejected_before_engine_creation(setting, monkeypatch):
    create_engine = MagicMock()
    monkeypatch.setattr("grp_app.database.create_engine", create_engine)
    monkeypatch.setenv(setting, "remote.example.com")

    with pytest.raises(ValueError, match="local PostgreSQL"):
        make_engine("postgresql+psycopg://u:p@127.0.0.1:5433/grp_dev")

    create_engine.assert_not_called()


def test_loopback_database_urls_are_accepted():
    assert_local_database_url("postgresql+psycopg://u:p%40ss@127.0.0.1:5432/grp")


def test_workflow_and_input_validation():
    with TestClient(app) as client:
        good = client.post("/api/v1/intake/preview", json={"text": "Water leak", "language": "en"})
        bad = client.post("/api/v1/intake/preview", json={"text": "x", "language": "en"})
        assert good.status_code == 200
        assert good.json()["provider"] == "deterministic-mock"
        assert good.json()["official_grievance_created"] is False
        assert bad.status_code == 422
        telugu = client.post("/api/v1/intake/preview", json={"text": "మా గ్రామంలో నీటి సరఫరా లేదు", "language": "te"})
        assert telugu.status_code == 200
        assert telugu.json()["language"] == "te"
        assert telugu.json()["category_hint"] == "water"
        assert client.post("/api/v1/runtime/workflow", json={"text": "Road damage", "language": "en"}).status_code == 200


def test_runtime_status_reports_database_and_liquibase(monkeypatch):
    connection = MagicMock()
    connection.execute.side_effect = [MagicMock(), MagicMock(scalar_one=lambda: True)]
    context = MagicMock()
    context.__enter__.return_value = connection
    engine = MagicMock()
    engine.connect.return_value = context
    monkeypatch.setattr("grp_app.main.engine", engine)
    monkeypatch.setattr("grp_app.main.settings.openrouter_enabled", False)
    with TestClient(app) as client:
        response = client.get("/api/v1/runtime/status")
        assert response.status_code == 200
        assert response.json() == {
            "api": "ready", "database": "ready", "liquibase": "tracking",
            "workflow": "ready", "provider": "deterministic-mock",
        }


def test_runtime_status_reports_unavailable_migration_history(monkeypatch):
    connection = MagicMock()
    connection.execute.side_effect = [MagicMock(), MagicMock(scalar_one=lambda: False)]
    context = MagicMock()
    context.__enter__.return_value = connection
    engine = MagicMock()
    engine.connect.return_value = context
    monkeypatch.setattr("grp_app.main.engine", engine)
    with TestClient(app) as client:
        response = client.get("/api/v1/runtime/status")
    assert response.status_code == 200
    assert response.json()["database"] == "ready"
    assert response.json()["liquibase"] == "unavailable"


def test_malformed_provider_output_is_sanitized(monkeypatch):
    monkeypatch.setattr("grp_app.workflow.settings.mock_provider_mode", "malformed")
    with TestClient(app) as client:
        response = client.post("/api/v1/intake/preview", json={"text": "Synthetic sample", "language": "en"})
        assert response.status_code == 502
        assert response.json()["detail"] == "Workflow provider returned invalid structured output"
        assert "password" not in response.text.lower()


def test_development_endpoint_is_not_registered_outside_development():
    env = os.environ.copy()
    env["APP_ENV"] = "production"
    script = (
        "from grp_app.main import app; "
        "paths = [route.path for route in app.routes]; "
        "assert not any(path in paths for path in ['/api/v1/dev/workflow', '/api/v1/runtime/workflow', '/api/v1/intake/preview', '/api/v1/runtime/status'])"
    )
    subprocess.run([sys.executable, "-c", script], check=True, env=env)
