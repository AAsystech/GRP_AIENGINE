import json

import pytest

from grp_app.identity_contracts import (RegistrationRequest, challenge_binding, new_session_token,
                                        normalize_email, normalize_mobile, session_digest, verify_binding)
from grp_app.intake_ai import build_understanding_graph
from grp_app.providers import OpenRouterClient, ProviderError


def request(**overrides):
    return RegistrationRequest(**({'first_name': 'Test', 'last_name': 'Person', 'mobile': '+1 (202) 555-0123',
        'country_id': 1, 'state_area_id': 2, 'district_area_id': 3, 'sub_district_area_id': 4,
        'local_body_area_id': 5, 'city_area_id': 6, 'address_line1': 'Synthetic', 'postal_code': '12345'} | overrides))


def test_registration_binding_changes_with_profile_purpose_and_contact():
    key = b'k' * 32
    original = request()
    binding = challenge_binding(key, purpose='REGISTER', contact=original.mobile, challenge_id='abc', request=original)
    altered = request(first_name='Different')
    assert not verify_binding(binding, challenge_binding(key, purpose='REGISTER', contact=original.mobile, challenge_id='abc', request=altered))
    with pytest.raises(ValueError):
        challenge_binding(key, purpose='REGISTER', contact='+12025550124', challenge_id='abc', request=original)
    with pytest.raises(ValueError):
        challenge_binding(key, purpose='LOGIN', contact=original.mobile, challenge_id='abc', request=original)


def test_contacts_are_conservative_and_session_tokens_unique():
    assert normalize_mobile('+91 98765 43210') == '+919876543210'
    with pytest.raises(ValueError):
        normalize_mobile('9876543210')
    assert normalize_email('User@EXAMPLE.COM') == 'User@example.com'
    with pytest.raises(ValueError):
        normalize_email('broken..name@example.com')
    token = new_session_token()
    assert token != new_session_token()
    assert session_digest(token, b'k' * 32) != session_digest(token, b'z' * 32)


def test_graph_calls_provider_and_rejects_schema_invalid_output():
    calls = []
    response = {'language': 'en', 'subject': 'Example', 'summary': 'Synthetic issue',
                'clarification_question': None, 'uncertainty': None}
    def transport(url, headers, payload, timeout):
        calls.append(payload)
        return {'choices': [{'message': {'content': json.dumps(response)}}]}
    graph = build_understanding_graph(OpenRouterClient('synthetic-key', transport=transport), 'candidate-model', ['approved-provider'])
    assert graph.invoke({'text': 'Synthetic issue'})['result'].subject == 'Example'
    assert calls[0]['provider']['only'] == ['approved-provider']
    graph.invoke({'text': 'Synthetic issue', 'clarification_history': [
        {'question': 'When did it start?', 'answer': 'Yesterday'}]})
    user_context = json.loads(calls[1]['messages'][1]['content'])
    assert user_context['citizen_narrative'] == 'Synthetic issue'
    assert user_context['clarification_history'] == [{'question': 'When did it start?', 'answer': 'Yesterday'}]
    response['language'] = 'unsupported'
    with pytest.raises(ProviderError, match='schema validation'):
        graph.invoke({'text': 'Synthetic issue'})
