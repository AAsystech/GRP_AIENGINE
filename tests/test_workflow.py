import pytest
from pydantic import ValidationError

from grp_app.agents.grievance_intake.schemas import IntakeResult
from grp_app.agents.supervisor.schemas import SupervisorDecision


@pytest.mark.parametrize("language,title", [("en", "Water supply"), ("te", "నీటి సరఫరా")])
def test_intake_contract_preserves_supported_languages(language, title):
    result = IntakeResult(
        title=title,
        summary=title,
        category=None,
        subcategory=None,
        language=language,
        location_clues=[],
        explicit_location=False,
        uncertainty=[],
    )
    assert result.title == title and result.language == language


def test_intake_and_supervisor_reject_unrecognized_or_malformed_results():
    with pytest.raises(ValidationError):
        IntakeResult(
            title="",
            summary="Report",
            category=None,
            subcategory=None,
            language="unknown-language",
            location_clues=[],
            explicit_location=False,
            uncertainty=[],
        )
    with pytest.raises(ValidationError):
        SupervisorDecision(next_action="resolution_planning", reason="Not in scope")
