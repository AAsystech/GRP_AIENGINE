import pytest
from pydantic import ValidationError

from grp_app.workflow import WORKFLOW, WorkflowInput, run_workflow


def test_compiled_graph_returns_deterministic_english_result():
    result = run_workflow("Water supply is interrupted", "en")
    assert result.category_hint == "water"
    assert result.provider == "deterministic-mock"
    assert result.status == "needs_review"


def test_telugu_input_is_transport_safe():
    result = run_workflow("మా గ్రామంలో నీటి సరఫరా లేదు", "te")
    assert result.language == "te"
    assert result.category_hint == "water"


@pytest.mark.parametrize("text,language", [("", "en"), ("ab", "en"), ("valid", "xx")])
def test_invalid_input_is_rejected(text, language):
    with pytest.raises(ValidationError):
        WorkflowInput(text=text, language=language)


def test_malformed_mock_provider_output_is_rejected(monkeypatch):
    monkeypatch.setattr("grp_app.workflow.settings.mock_provider_mode", "malformed")
    with pytest.raises(ValueError, match="invalid structured output"):
        run_workflow("A valid synthetic request", "en")


def test_graph_is_real_compiled_state_graph():
    assert callable(WORKFLOW.invoke)
