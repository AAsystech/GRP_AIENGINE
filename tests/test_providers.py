import json
import base64
import io
import logging
import uuid
from unittest.mock import MagicMock
from urllib.error import HTTPError

import pytest
from pydantic import ValidationError

from grp_app.providers import MSG91Client, OpenRouterClient, ProviderError, json_transport, provider_error_category, provider_error_markers
from grp_app.citizen_identity import CitizenIdentity, IdentityFailure
from grp_app.challenge_crypto import encrypt_request_id
from grp_app.identity_contracts import RegistrationRequest
from grp_app.settings import Settings


def test_msg91_widget_contract_and_identifier_binding():
    calls = []
    responses = iter([{'type': 'success', 'message': 'request-id'},
                      {'type': 'success', 'message': 'resent'},
                      {'type': 'success', 'message': 'provider-token'},
                      {'type': 'success', 'message': '919999999999'}])

    def transport(url, headers, payload, timeout):
        calls.append((url, headers, payload, timeout))
        return next(responses)

    client = MSG91Client('test-key', 'test-widget', transport=transport)
    assert client.send('919999999999') == 'request-id'
    assert client.retry('request-id') == 'resent'
    assert client.verify('request-id', '123456') == 'provider-token'
    client.verify_access_token('provider-token', '+919999999999')
    assert calls[0][0] == 'https://api.msg91.com/api/v5/widget/sendOtp'
    assert calls[0][1] == {'authkey': 'test-key', 'content-type': 'application/json'}
    assert calls[0][2] == {'widgetId': 'test-widget', 'identifier': '919999999999'}
    assert calls[1][2] == {'widgetId': 'test-widget', 'reqId': 'request-id'}
    assert calls[2][2]['otp'] == '123456'
    assert calls[3][0] == 'https://control.msg91.com/api/v5/widget/verifyAccessToken'
    assert calls[3][2] == {'access-token': 'provider-token'}


def test_msg91_provider_failure_and_wrong_identifier_fail_closed():
    client = MSG91Client('key', 'widget', transport=lambda *args: {'type': 'error', 'message': 'private'})
    with pytest.raises(ProviderError, match='rejected') as exc:
        client.send('synthetic')
    assert 'private' not in str(exc.value)
    client = MSG91Client('key', 'widget', transport=lambda *args: {'type': 'success', 'message': 'other'})
    with pytest.raises(ProviderError, match='does not match'):
        client.verify_access_token('token', 'expected')


def test_msg91_access_token_timeout_is_uncertain_and_audited_as_provider_failure(caplog):
    challenge = uuid.uuid4()
    encryption_key = b'e' * 32
    encrypted_request = encrypt_request_id(encryption_key, challenge, 'LOGIN', 'synthetic-request')
    statements = []

    class Result:
        rowcount = 1

        def first(self):
            return (encrypted_request,)

    class Connection:
        def execute(self, statement, params=None):
            statements.append((str(statement), params or {}))
            if 'RETURNING provider_request_ciphertext' in str(statement):
                return Result()
            return Result()

    class Transaction:
        def __enter__(self):
            return Connection()

        def __exit__(self, *_):
            return False

    class Engine:
        def begin(self):
            return Transaction()

    class TimeoutProvider:
        def verify(self, request_id, otp):
            assert request_id == 'synthetic-request'
            assert otp == '123456'
            return 'synthetic-access-token'

        def verify_access_token(self, token, expected_identifier):
            assert token == 'synthetic-access-token'
            raise ProviderError('sanitized provider failure', category='timeout')

    identity = CitizenIdentity(Engine(), TimeoutProvider(), encryption_key, b'b' * 32, b's' * 32)
    with caplog.at_level(logging.WARNING, logger='uvicorn.error'):
        with pytest.raises(IdentityFailure) as failure:
            identity._verify(challenge, 'LOGIN', '+919876543210', '123456')

    assert failure.value.code == 'unavailable'
    assert isinstance(failure.value.correlation_id, uuid.UUID)
    assert any("state='UNCERTAIN'" in statement for statement, _ in statements)
    audit = next(params for statement, params in statements if 'record_auth_failure' in statement)
    assert audit['reason'] == 'PROVIDER'
    assert '123456' not in caplog.text
    assert 'synthetic-access-token' not in caplog.text
    assert '+919876543210' not in caplog.text


def test_provider_http_error_categories_never_include_response_data(monkeypatch):
    opener = MagicMock()
    opener.open.side_effect = HTTPError('https://provider.invalid/', 401, 'private', {},
                                       io.BytesIO(b'{"type":"error","message":"invalid authkey private-contact"}'))
    monkeypatch.setattr('grp_app.providers.build_opener', lambda *_: opener)
    with pytest.raises(ProviderError) as exc:
        json_transport('https://provider.invalid/', {}, {}, 2)
    assert exc.value.http_status == 401
    assert exc.value.category == 'authentication'
    assert exc.value.business_status == 'rejected'
    assert 'private-contact' not in str(exc.value)


@pytest.mark.parametrize(('message', 'category'), [
    ('Invalid Widget ID', 'widget_id_invalid'),
    ('Widget not found', 'widget_not_found'),
    ('Widget is disabled', 'widget_disabled'),
    ('Widget is not allowed', 'widget_request_not_allowed'),
    ('Invalid Widget Captcha Token', 'captcha_configuration'),
    ('AuthenticationFailure', 'authentication'),
])
def test_provider_error_categories_are_fixed_and_specific(message, category):
    assert provider_error_category({'message': message}) == category


def test_provider_markers_never_include_provider_values():
    markers = provider_error_markers({'message': 'Widget not enabled for secret@example.invalid +919876543210 otp 123456 secretToken'})
    assert markers == ('enabled', 'not', 'widget')


def test_challenge_failure_logs_only_sanitized_diagnostics(caplog):
    engine = MagicMock()
    provider = MagicMock()
    provider.send.side_effect = ProviderError('private-provider-response', category='authentication',
                                              http_status=401, business_status='rejected')
    service = CitizenIdentity(engine, provider, bytes([1])*32, bytes([2])*32, bytes([3])*32)
    service._throttle = MagicMock()
    profile = RegistrationRequest(first_name='PrivateName', last_name='Citizen', mobile='+12025550198',
        country_id=1, state_area_id=1, district_area_id=2, sub_district_area_id=3,
        local_body_area_id=4, city_area_id=5, address_line1='Private Address', postal_code='500001')
    with caplog.at_level(logging.WARNING, logger='uvicorn.error'):
        with pytest.raises(IdentityFailure):
            service.begin('REGISTER', profile.mobile, 'private-ip', profile)
    assert 'operation=provider_send' in caplog.text
    assert 'category=authentication' in caplog.text and 'provider_status=401' in caplog.text
    assert 'business_status=rejected' in caplog.text and 'correlation_id=' in caplog.text
    for value in ('+12025550198', 'PrivateName', 'Private Address', 'private-ip', 'private-provider-response'):
        assert value not in caplog.text


def test_openrouter_supports_owner_selected_default_routing_and_fails_on_invalid_output():
    calls = []
    def transport(url, headers, payload, timeout):
        calls.append(payload)
        return {'choices': [{'message': {'content': json.dumps({'subject': 'sample'})}}]}
    client = OpenRouterClient('key', transport=transport)
    assert client.chat('model', [{'role': 'user', 'content': 'synthetic'}], {'name': 'result'}, []) == {'subject': 'sample'}
    assert calls[0]['provider']['allow_fallbacks'] is False
    assert calls[0]['provider']['zdr'] is True
    assert calls[0]['provider']['data_collection'] == 'deny'
    assert 'only' not in calls[0]['provider']
    assert client.chat('model', [{'role': 'user', 'content': 'synthetic'}], {'name': 'result'}, ['approved']) == {'subject': 'sample'}
    assert calls[1]['provider']['only'] == ['approved']
    client = OpenRouterClient('key', transport=lambda *args: {'choices': [{'message': {'content': 'bad'}}]})
    with pytest.raises(ProviderError):
        client.chat('model', [{'role': 'user', 'content': 'synthetic'}], {'name': 'result'}, ['approved'])


def test_openrouter_transcription_uses_safe_routing_and_returns_only_validated_text():
    calls = []

    def transport(url, headers, payload, timeout):
        calls.append((url, headers, payload, timeout))
        return {'text': 'Synthetic Telugu voice transcript'}

    client = OpenRouterClient('synthetic-key', transport=transport)
    assert client.transcribe('openai/whisper-large-v3', b'synthetic-audio', 'webm', 'te', []) == 'Synthetic Telugu voice transcript'
    url, headers, payload, _ = calls[0]
    assert url.endswith('/audio/transcriptions')
    assert headers == {'Authorization': 'Bearer synthetic-key', 'Content-Type': 'application/json'}
    assert payload['input_audio']['format'] == 'webm'
    assert payload['input_audio']['data'] == base64.b64encode(b'synthetic-audio').decode('ascii')
    assert payload['language'] == 'te'
    assert payload['provider']['zdr'] is True
    assert payload['provider']['data_collection'] == 'deny'
    assert payload['provider']['allow_fallbacks'] is False
    client = OpenRouterClient('synthetic-key', transport=lambda *args: {'text': ''})
    with pytest.raises(ProviderError, match='invalid transcription'):
        client.transcribe('model', b'audio', 'wav', None, [])


def test_openrouter_speech_returns_bounded_audio_and_safe_routing():
    calls = []

    def binary_transport(url, headers, payload, timeout):
        calls.append((url, headers, payload, timeout))
        return b'\xFF\xFBsynthetic-mp3', 'audio/mpeg', 200

    client = OpenRouterClient('synthetic-key', binary_transport=binary_transport)
    audio, content_type = client.synthesize_speech('synthetic-model', 'Synthetic confirmation', 'synthetic-voice', [])
    assert audio.startswith(b'\xFF\xFB') and content_type == 'audio/mpeg'
    url, headers, payload, _ = calls[0]
    assert url.endswith('/audio/speech')
    assert payload['response_format'] == 'mp3'
    assert payload['provider']['zdr'] is True
    assert payload['provider']['data_collection'] == 'deny'
    assert payload['provider']['allow_fallbacks'] is False
    assert client.last_http_status == 200


def test_enabled_integrations_require_configuration():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, msg91_enabled=True)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, openrouter_enabled=True)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, openrouter_base_url='https://untrusted.example/api/v1')
    with pytest.raises(ValidationError):
        Settings(_env_file=None, openrouter_grievance_content_approved=True)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, identity_enabled=True, msg91_enabled=True, msg91_auth_key='key', msg91_widget_id='id')


def test_identity_keys_are_distinct_and_32_bytes():
    keys = [base64.urlsafe_b64encode(bytes([i]) * 32).decode('ascii') for i in (1, 2, 3)]
    kwargs = dict(_env_file=None, identity_enabled=True, msg91_enabled=True, msg91_auth_key='key', msg91_widget_id='id',
                  identity_challenge_encryption_key=keys[0], identity_binding_hmac_key=keys[1], identity_session_hmac_key=keys[2])
    assert Settings(**kwargs).identity_enabled
    kwargs['identity_session_hmac_key'] = keys[0]
    with pytest.raises(ValidationError):
        Settings(**kwargs)
