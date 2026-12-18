from dataclasses import replace
from uuid import uuid4

import pytest

from grp_app.providers.openrouter import GrievanceContext, GrievancePolicy, PrivacyDenied


def test_arbitrary_grievance_content_is_allowed_but_invalid_run_scope_is_denied():
    policy = GrievancePolicy(b"x" * 32)
    context = GrievanceContext(uuid4(), 1, 1, "A fictional water tap is damaged near a market.")
    messages = [{"role": "user", "content": context.source_text}]
    policy.assert_text_allowed(context, messages)
    with pytest.raises(PrivacyDenied):
        policy.assert_text_allowed(replace(context, user_id=0), messages)


def test_model_context_removes_recognizable_contacts_and_labeled_secrets():
    from grp_app.agents.investigation import minimize_grievance_text

    text = "A street lamp failed. Contact resident@example.invalid or +91 98765 43210. OTP: 123456 password=hunter2"
    safe = minimize_grievance_text(text)
    assert "street lamp failed" in safe
    for sensitive in ("resident@example.invalid", "98765 43210", "123456", "hunter2"):
        assert sensitive not in safe
