import json
import os
import subprocess
import sys
import uuid
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from fastapi import HTTPException

import pytest
from pydantic import SecretStr

from grp_app.database import assert_local_database_url, make_engine, schema_ready
from grp_app.citizen_identity import IdentityFailure
from grp_app.main import (AIIntakeRequest, GrievanceAttachmentUpload, GrievanceSubmitRequest,
                          _decode_attachment, _decode_voice_input, app)


def test_liveness():
    with TestClient(app) as client:
        assert client.get("/health/live").json() == {"status": "alive"}


def test_grievance_attachment_validation_and_repr_are_safe():
    encoded = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j9z0AAAAASUVORK5CYII='
    payload = GrievanceAttachmentUpload(file_name='synthetic.png', content_type='image/png', content_base64=encoded)
    content, digest = _decode_attachment(payload)
    assert content.startswith(b'\x89PNG\r\n\x1a\n')
    assert digest.hex() == '300c37bff98beb89a137c551d2ed6884db314998944fe9c1d8d58e195a95d8c0'
    assert encoded not in repr(payload)

    mismatched = GrievanceAttachmentUpload(file_name='synthetic.png', content_type='image/png',
                                           content_base64='JVBERi0xLjQ=')
    with pytest.raises(HTTPException) as error:
        _decode_attachment(mismatched)
    assert getattr(error.value, 'status_code', None) == 422


def test_single_submit_contract_accepts_text_or_original_voice_recording():
    from pydantic import ValidationError

    common = {'idempotency_key': str(uuid.uuid4()), 'language': 'en', 'source_channel': 'WEB'}
    text = GrievanceSubmitRequest(**common, input_mode='TEXT', description='A blocked drainage grate.')
    assert _decode_voice_input(text) is None

    encoded = 'ZmljdGlvbmFsLWF1ZGlv'
    voice = GrievanceSubmitRequest(**common, input_mode='VOICE', audio_base64=encoded,
                                   audio_format='webm', external_ai_consent=True)
    content, media_type = _decode_voice_input(voice) or (b'', '')
    assert content == b'fictional-audio'
    assert media_type == 'audio/webm'
    assert encoded not in repr(voice)

    with pytest.raises(ValidationError):
        GrievanceSubmitRequest(**common, input_mode='VOICE', description='Not allowed with voice',
                               audio_base64=encoded, audio_format='webm')
    with pytest.raises(ValidationError):
        GrievanceSubmitRequest(**common, input_mode='TEXT', audio_base64=encoded, audio_format='webm')
    malformed = GrievanceSubmitRequest(**common, input_mode='VOICE', audio_base64='!!!!!!!!', audio_format='webm')
    with pytest.raises(HTTPException) as error:
        _decode_voice_input(malformed)
    assert error.value.status_code == 422


def test_ai_intake_accepts_voice_transcript_length_and_bounds_clarification_history():
    from pydantic import ValidationError

    exchange = {'question': 'When did it begin?', 'answer': 'Yesterday'}
    request = AIIntakeRequest(text='x' * 10_000, language='en', clarification_history=[exchange] * 5)
    assert len(request.text) == 10_000
    assert len(request.clarification_history) == 5
    with pytest.raises(ValidationError):
        AIIntakeRequest(text='x' * 10_001, language='en')
    with pytest.raises(ValidationError):
        AIIntakeRequest(text='Issue', language='en', clarification_history=[exchange] * 6)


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


def test_provider_outage_during_login_verification_returns_safe_503_without_session(monkeypatch):
    class UnavailableIdentity:
        def login(self, challenge_id, contact, otp):
            raise IdentityFailure('unavailable')

    monkeypatch.setattr('grp_app.main.identity_service', lambda: UnavailableIdentity())
    with TestClient(app) as client:
        response = client.post('/api/v1/identity/login/verify', json={
            'challenge_id': str(uuid.uuid4()), 'contact': '+919876543210', 'otp': '123456'})

    assert response.status_code == 503
    assert response.json() == {'detail': 'Unable to complete the request'}
    assert 'set-cookie' not in response.headers


def test_identity_provider_failure_returns_safe_correlation_header(monkeypatch):
    correlation = uuid.uuid4()

    class UnavailableIdentity:
        def login(self, challenge_id, contact, otp):
            raise IdentityFailure('unavailable', correlation_id=correlation)

    monkeypatch.setattr('grp_app.main.identity_service', lambda: UnavailableIdentity())
    with TestClient(app) as client:
        response = client.post('/api/v1/identity/login/verify', json={
            'challenge_id': str(uuid.uuid4()), 'contact': '+919876543210', 'otp': '123456'})

    assert response.status_code == 503
    assert response.json() == {'detail': 'Unable to complete the request'}
    assert response.headers['x-correlation-id'] == str(correlation)
    assert response.headers['cache-control'] == 'no-store'
    assert 'set-cookie' not in response.headers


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
    service.principal.side_effect = IdentityFailure('unauthorized')
    monkeypatch.setattr('grp_app.main.identity_service', lambda: service)
    with TestClient(app) as client:
        response = client.post('/api/v1/ai/intake/understanding', json={
            'text': 'Private synthetic complaint text', 'language': 'en'})
    assert response.status_code == 401
    assert 'Private synthetic' not in response.text
    service.principal.assert_called_once()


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
            "workflow": "ready", "provider": "deterministic-mock", "content_ai": "unavailable",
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


def test_ai_content_requires_recorded_privacy_approval_before_provider_call(monkeypatch, caplog):
    from grp_app.citizen_identity import IdentityFailure

    service = MagicMock()
    service.principal.return_value = {'user_id': 91, 'user_type': '1'}
    monkeypatch.setattr('grp_app.main.identity_service', lambda: service)
    monkeypatch.setattr('grp_app.main.read_application_access',
                        lambda actor: {'roles': ['CITIZEN'], 'permissions': []})
    monkeypatch.setattr('grp_app.main.settings.openrouter_enabled', True)
    monkeypatch.setattr('grp_app.main.settings.openrouter_api_key', SecretStr('synthetic-test-key'))
    monkeypatch.setattr('grp_app.main.settings.openrouter_grievance_content_approved', False)
    monkeypatch.setattr('grp_app.main.OpenRouterClient', lambda *args, **kwargs: pytest.fail('provider must not be called'))
    with caplog.at_level('WARNING', logger='uvicorn.error'), TestClient(app) as client:
        response = client.post('/api/v1/ai/intake/understanding', json={
            'text': 'Synthetic private detail must not be forwarded', 'language': 'en',
            'external_ai_consent': True},
            cookies={'grp_session': 'synthetic-session'})
    assert response.status_code == 503
    assert response.json() == {'detail': 'AI assistance is unavailable'}
    assert 'privacy_approval_pending' in caplog.text
    assert 'Synthetic private detail' not in caplog.text


def test_runtime_status_shows_openrouter_privacy_gate_without_secret(monkeypatch):
    connection = MagicMock()
    connection.execute.side_effect = [MagicMock(), MagicMock(scalar_one=lambda: True)]
    context = MagicMock()
    context.__enter__.return_value = connection
    engine = MagicMock()
    engine.connect.return_value = context
    monkeypatch.setattr('grp_app.main.engine', engine)
    monkeypatch.setattr('grp_app.main.settings.openrouter_enabled', True)
    monkeypatch.setattr('grp_app.main.settings.openrouter_grievance_content_approved', False)
    with TestClient(app) as client:
        response = client.get('/api/v1/runtime/status')
    assert response.status_code == 200
    assert response.json()['provider'] == 'openrouter'
    assert response.json()['content_ai'] == 'approval_pending'


def test_local_synthetic_approval_never_enables_citizen_data_processing(monkeypatch, caplog):
    service = MagicMock()
    service.principal.return_value = {'user_id': 91, 'user_type': '1'}
    monkeypatch.setattr('grp_app.main.identity_service', lambda: service)
    monkeypatch.setattr('grp_app.main.read_application_access',
                        lambda actor: {'roles': ['CITIZEN'], 'permissions': []})
    monkeypatch.setattr('grp_app.main.settings.openrouter_enabled', True)
    monkeypatch.setattr('grp_app.main.settings.openrouter_api_key', 'synthetic-test-key')
    monkeypatch.setattr('grp_app.main.settings.openrouter_grievance_content_approved', True)
    monkeypatch.setattr('grp_app.main.settings.openrouter_grievance_approval_reference', 'LOCAL-SYNTHETIC-TEST')
    monkeypatch.setattr('grp_app.main.OpenRouterClient', lambda *args, **kwargs: pytest.fail('provider must not receive citizen input'))
    with caplog.at_level('WARNING', logger='uvicorn.error'), TestClient(app) as client:
        response = client.post('/api/v1/ai/intake/understanding', json={
            'text': 'Fictional citizen data must not be forwarded', 'language': 'en',
            'external_ai_consent': True}, cookies={'grp_session': 'synthetic-session'})
    assert response.status_code == 503
    assert response.json() == {'detail': 'AI assistance is unavailable'}
    assert 'category=synthetic_only' in caplog.text
    assert 'Fictional citizen data' not in caplog.text


def test_development_smoke_route_uses_fixed_fictional_input(monkeypatch, tmp_path):
    from grp_app.ai.schemas import IntakeUnderstanding
    calls = []

    class FakeClient:
        last_http_status = 200

        def structured_chat(self, model, messages, output_type, providers):
            calls.append(model)
            assert providers == []
            user_message = json.loads(messages[1]['content'])
            assert user_message['citizen_narrative'].startswith('In the fictional village')
            assert 'contact' not in user_message['citizen_narrative'].casefold()
            return IntakeUnderstanding(language='en', subject='Synthetic water leak',
                summary='A fictional pipe is leaking near a school.',
                clarification_question=None, uncertainty=None)

    monkeypatch.setattr('grp_app.main.settings.openrouter_enabled', True)
    monkeypatch.setattr('grp_app.main.settings.openrouter_api_key', SecretStr('synthetic-test-key'))
    monkeypatch.setattr('grp_app.main.settings.openrouter_grievance_content_approved', True)
    monkeypatch.setattr('grp_app.main.settings.openrouter_grievance_approval_reference', 'LOCAL-SYNTHETIC-TEST')
    monkeypatch.setattr('grp_app.main.ipaddress.ip_address', lambda host: type('LocalAddress', (), {'is_loopback': True})())
    monkeypatch.setattr('grp_app.main.SMOKE_ATTEMPT_MARKER', tmp_path / 'synthetic-smoke.once')
    monkeypatch.setattr('grp_app.main.OpenRouterClient', lambda *args, **kwargs: FakeClient())
    with TestClient(app) as client:
        response = client.post('/api/v1/dev/openrouter/synthetic-smoke')
        duplicate = client.post('/api/v1/dev/openrouter/synthetic-smoke')
    assert response.status_code == 200
    assert response.json()['provider'] == 'openrouter'
    assert response.json()['result']['subject'] == 'Synthetic water leak'
    assert duplicate.status_code == 429
    assert len(calls) == 1


def test_runtime_status_marks_synthetic_only_ai_mode(monkeypatch):
    connection = MagicMock()
    connection.execute.side_effect = [MagicMock(), MagicMock(scalar_one=lambda: True)]
    context = MagicMock()
    context.__enter__.return_value = connection
    engine = MagicMock()
    engine.connect.return_value = context
    monkeypatch.setattr('grp_app.main.engine', engine)
    monkeypatch.setattr('grp_app.main.settings.openrouter_enabled', True)
    monkeypatch.setattr('grp_app.main.settings.openrouter_api_key', 'synthetic-test-key')
    monkeypatch.setattr('grp_app.main.settings.openrouter_grievance_content_approved', True)
    monkeypatch.setattr('grp_app.main.settings.openrouter_grievance_approval_reference', 'LOCAL-SYNTHETIC-TEST')
    with TestClient(app) as client:
        response = client.get('/api/v1/runtime/status')
    assert response.status_code == 200
    assert response.json()['content_ai'] == 'synthetic_only'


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
        "assert not any(path in paths for path in ['/api/v1/dev/workflow', '/api/v1/dev/openrouter/synthetic-smoke', '/api/v1/runtime/workflow', '/api/v1/intake/preview', '/api/v1/runtime/status'])"
    )
    subprocess.run([sys.executable, "-c", script], check=True, env=env)
