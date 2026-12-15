import json

import pytest

from grp_app.identity_contracts import (RegistrationRequest, challenge_binding, new_session_token,
                                        normalize_email, normalize_mobile, session_digest, verify_binding)
from grp_app.intake_ai import build_case_processing_graph, build_understanding_graph
from grp_app.ai.schemas import CaseProcessingRecommendation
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
    assert graph.invoke({'text': 'Synthetic issue'})['processing_status'] == 'READY_FOR_CITIZEN_REVIEW'
    assert calls[0]['provider']['only'] == ['approved-provider']
    graph.invoke({'text': 'Synthetic issue', 'clarification_history': [
        {'question': 'When did it start?', 'answer': 'Yesterday'}]})
    # The second provider call is the no-history replay above; the third call
    # is the one that carries this prior citizen clarification exchange.
    user_context = json.loads(calls[2]['messages'][1]['content'])
    assert user_context['citizen_narrative'] == 'Synthetic issue'
    assert user_context['clarification_history'] == [{'question': 'When did it start?', 'answer': 'Yesterday'}]
    response['clarification_question'] = 'Which public location is affected?'
    clarification = graph.invoke({'text': 'Synthetic issue'})
    assert clarification['processing_status'] == 'CLARIFICATION_REQUIRED'
    assert clarification['result'].clarification_question == 'Which public location is affected?'
    response['language'] = 'unsupported'
    with pytest.raises(ProviderError, match='schema validation'):
        graph.invoke({'text': 'Synthetic issue'})


def test_processing_graph_routes_uncertain_recommendations_to_human_review():
    class FakeClient:
        def structured_chat(self, model, messages, output_type, providers):
            assert output_type is CaseProcessingRecommendation
            assert providers == []
            return CaseProcessingRecommendation(
                lead_department_id=None, supporting_department_ids=[], officer_user_id=None,
                priority=None, related_ticket_ids=[], proposed_actions=[],
                citizen_message='The case needs review.', officer_message='Review the case.',
                requires_human_review=True, uncertainty_codes=['NO_ELIGIBLE_OFFICER'],
            )

    graph = build_case_processing_graph(FakeClient(), 'synthetic-model', [])
    result = graph.invoke({
        'narrative': 'Fictional pipe leak.', 'departments': [], 'officers': [], 'related_cases': [],
    })
    assert result['processing_status'] == 'HUMAN_REVIEW_REQUIRED'
    assert result['result'].officer_user_id is None
