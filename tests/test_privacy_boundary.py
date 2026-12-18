from dataclasses import replace
from uuid import uuid4

import pytest

from grp_app.providers.openrouter import (
    SYNTHETIC_SYSTEM,
    SYNTHETIC_TEXT,
    PrivacyDenied,
    SyntheticContext,
    SyntheticFixturePolicy,
)


def test_legacy_environment_approval_cannot_authorize_citizen_content(monkeypatch):
    monkeypatch.setenv("OPENROUTER_GRIEVANCE_CONTENT_APPROVED", "true")
    monkeypatch.setenv("OPENROUTER_GRIEVANCE_APPROVAL_REFERENCE", "arbitrary-reference")
    policy = SyntheticFixturePolicy(b"x" * 32)
    run_id = uuid4()
    context = SyntheticContext(
        run_id,
        1,
        1,
        "water_en",
        policy.issue_marker(run_id, 1, 1, "water_en"),
        SYNTHETIC_TEXT["water_en"],
    )
    private_context = replace(context, source_text="Private citizen content")
    with pytest.raises(PrivacyDenied):
        policy.assert_text_allowed(
            private_context,
            [
                {"role": "system", "content": SYNTHETIC_SYSTEM},
                {"role": "user", "content": private_context.source_text},
            ],
        )
