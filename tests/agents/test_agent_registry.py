from __future__ import annotations

import pytest
from pydantic import BaseModel

from grp_app.agents.contracts import (
    GeographyAgentInput, GlobalWorkflowState, IntakeAgentInput,
    ResolutionPlanningInput, RoutingAgentInput,
)
from grp_app.agents.registry import build_grievance_agents
from grp_app.agents.registry_core import AgentError, AgentToolAccess, validate_agent_cards
from grp_app.agents.supervisor.agent import SupervisorPlan
from grp_app.ai.schemas import CaseProcessingRecommendation, IntakeUnderstanding
from grp_app.agents.routing_assignment.agent import choose_assignment_candidate
from grp_app.tools.registry import build_shared_tool_registry


class FakeOpenRouter:
    def structured_chat(self, _model, _messages, schema, _providers):
        if schema is SupervisorPlan:
            return SupervisorPlan(delegations=["grievance_intake", "geography", "routing_assignment", "resolution_planning"],
                                  completion_reason="ALL_REQUIRED_WORK")
        if schema is IntakeUnderstanding:
            return IntakeUnderstanding(language="en", subject="Drainage overflow", summary="Drainage is overflowing.",
                clarification_question="Should never be shown", uncertainty=None, confirmed_facts=["overflow"],
                issue_category_id=1, location_query="Morthinagar", location_candidate_ids=[])
        if schema is CaseProcessingRecommendation:
            return CaseProcessingRecommendation(lead_department_id=7, supporting_department_ids=[],
                officer_user_id=71, priority="MEDIUM", related_ticket_ids=[], proposed_actions=[],
                citizen_message="The report is being reviewed.", officer_message="Review the reported issue.",
                requires_human_review=False, uncertainty_codes=[])
        if schema.__name__ == "Match":
            return schema(selected_area_id=10, confidence=0.95)
        if schema.__name__ == "_ResolutionOutput":
            return schema(proposed_actions=[{"description": "Inspect the affected drainage line.",
                                            "evidence_to_collect": ["Inspection record"]}],
                          uncertainty_codes=[])
        raise AssertionError(f"unexpected schema {schema.__name__}")


def test_agent_cards_and_registry_are_validated_and_capability_discoverable():
    assert validate_agent_cards() == ["supervisor", "grievance_intake", "geography", "routing_assignment", "resolution_planning"]
    registry, _ = build_grievance_agents(FakeOpenRouter(),
        {"supervisor": "m", "intake": "m", "geography": "m", "routing": "m", "planning": "m"}, [])
    assert registry.by_capability("location_resolution")[0].card.id == "geography"
    assert registry.get("supervisor").card.capabilities == ["workflow_orchestration"]
    with pytest.raises(AgentError, match="duplicate"):
        registry.register(registry.get("geography"))


def test_agent_tool_registry_rejects_tool_outside_agent_allowlist():
    tools = build_shared_tool_registry()
    access = AgentToolAccess("geography", frozenset({"search_geography"}), tools, maximum=2, max_model_calls=1)
    from grp_app.tools.grievance import Departments
    with pytest.raises(AgentError, match="not allowed"):
        access.invoke("get_departments", Departments(candidates=[]))


def test_assignment_prefers_least_loaded_officer_before_supervisor():
    candidates = [
        {"user_id": 8, "department_id": 7, "application_role": "SUPERVISOR", "designation_role_id": 3, "workload": 0},
        {"user_id": 12, "department_id": 7, "application_role": "OFFICER", "designation_role_id": 4, "workload": 3},
        {"user_id": 10, "department_id": 7, "application_role": "OFFICER", "designation_role_id": 4, "workload": 1},
        {"user_id": 2, "department_id": 6, "application_role": "OFFICER", "designation_role_id": 4, "workload": 0},
    ]
    assert choose_assignment_candidate(candidates, 7)["user_id"] == 10


def test_assignment_uses_supervisor_only_when_department_has_no_eligible_officer():
    candidates = [
        {"user_id": 8, "department_id": 7, "application_role": "SUPERVISOR", "designation_role_id": 3, "workload": 2},
        {"user_id": 12, "department_id": 6, "application_role": "OFFICER", "designation_role_id": 4, "workload": 0},
    ]
    assert choose_assignment_candidate(candidates, 7)["user_id"] == 8
    assert choose_assignment_candidate(candidates, 9) is None


def test_hierarchical_supervisor_delegates_to_all_typed_specialists():
    from grp_app.agents.registry import build_grievance_agents
    from grp_app.agents.contracts import IntakeAgentInput, GeographyAgentInput, RoutingAgentInput, ResolutionPlanningInput

    registry, supervisor = build_grievance_agents(FakeOpenRouter(),
        {"supervisor": "m", "intake": "m", "geography": "m", "routing": "m", "planning": "m"}, [])
    state = GlobalWorkflowState(workflow_id="CASE_PROCESSING:501", correlation_id="corr-1", ticket_id=501,
        required_agents=["grievance_intake", "geography", "routing_assignment", "resolution_planning"])
    inputs: dict[str, BaseModel] = {
        "grievance_intake": IntakeAgentInput(narrative="Drainage overflow near Morthinagar", language="en",
            categories=[{"id": 1, "label": "Drainage"}]),
        "geography": GeographyAgentInput(narrative="Drainage overflow near Morthinagar", location_query="Morthinagar",
            registered_area_ids=[10], candidates=[{"area_id": 10, "label": "Morthinagar"}]),
        "routing_assignment": RoutingAgentInput(narrative="Drainage overflow", title="Citizen grievance", language="en",
            departments=[{"id": 7, "label": "Drainage"}], eligible_staff=[{"user_id": 71, "department_id": 7,
                "application_role": "OFFICER", "designation": "Officer", "designation_role_id": 4, "workload": 1}],
            location_area_id=10),
        "resolution_planning": ResolutionPlanningInput(title="Citizen grievance", summary="Drainage", language="en",
            department_candidates=[{"id": 7, "label": "Drainage"}]),
    }
    result = supervisor.run(state, inputs)
    assert result["global_state"]["processing_status"] == "COMPLETE"
    assert set(result["global_state"]["completed_agents"]) == set(state.required_agents)
    assert result["results"]["grievance_intake"]["output"]["understanding"]["clarification_question"] is None
    assert result["results"]["geography"]["output"]["selected_area_id"] == 10
    assert result["results"]["routing_assignment"]["output"]["recommendation"]["officer_user_id"] == 71
    assert result["results"]["resolution_planning"]["output"]["proposed_actions"]
    assert result["supervisor_executions"]
    assert all(item["agent_id"] == "supervisor" for item in result["supervisor_executions"])
