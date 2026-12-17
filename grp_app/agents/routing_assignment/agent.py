from __future__ import annotations

from pathlib import Path
from pydantic import BaseModel

from grp_app.agents.contracts import RoutingAgentInput, RoutingAgentOutput
from grp_app.agents.registry_core import AgentCard, AgentToolAccess
from grp_app.ai.graphs.processing import build_case_processing_graph
from grp_app.providers import OpenRouterClient
from grp_app.tools.grievance import CandidateQuery, Departments


def choose_assignment_candidate(candidates: list[dict[str, object]], department_id: int | None) -> dict[str, object] | None:
    """Choose the least-loaded eligible officer, then supervisor, from database facts."""
    department_staff = [item for item in candidates
        if item.get("department_id") == department_id
        and item.get("designation_role_id") is not None
        and item.get("application_role") in {"OFFICER", "SUPERVISOR"}]

    def workload_order(item: dict[str, object]) -> tuple[int, int]:
        try:
            workload = max(0, int(item.get("workload", 0)))
            user_id = int(item.get("user_id", 0))
        except (TypeError, ValueError):
            return (2**31, 2**63 - 1)
        return workload, user_id

    for role in ("OFFICER", "SUPERVISOR"):
        eligible = sorted((item for item in department_staff if item.get("application_role") == role),
                          key=workload_order)
        if eligible:
            return eligible[0]
    return None


class RoutingAssignmentAgent:
    card = AgentCard.model_validate_json(Path(__file__).with_name("agent_card.json").read_text(encoding="utf-8"))
    input_model = RoutingAgentInput
    output_model = RoutingAgentOutput

    def __init__(self, client: OpenRouterClient, model: str, providers: list[str]) -> None:
        self.client, self.model, self.providers = client, model, providers

    def invoke(self, payload: BaseModel, tools: AgentToolAccess) -> RoutingAgentOutput:
        request = RoutingAgentInput.model_validate(payload)
        departments = tools.invoke("get_departments", Departments(candidates=request.departments))
        staff = tools.invoke("find_eligible_employees", CandidateQuery(candidates=request.eligible_staff))
        related = tools.invoke("find_related_grievances", CandidateQuery(candidates=request.related_cases))
        system_prompt = (Path(__file__).parent / "prompts" / "system.md").read_text(encoding="utf-8")
        graph = build_case_processing_graph(tools.bounded_client(self.client), self.model, self.providers, system_prompt)
        result = graph.invoke({"narrative": request.narrative, "title": request.title,
            "summary": request.summary, "category_id": request.category_id,
            "location_area_id": request.location_area_id, "language": request.language,
            "departments": departments.candidates, "officers": staff.candidates,
            "related_cases": related.candidates})["result"]
        department_id = result.lead_department_id
        selected = choose_assignment_candidate(staff.candidates, department_id)
        selected_id = int(selected["user_id"]) if selected else None
        recipient_role = str(selected["application_role"]) if selected else None
        designation = str(selected["designation"]) if selected and selected.get("designation") else None
        designation_role_id = int(selected["designation_role_id"]) if selected and selected.get("designation_role_id") else None
        recommendation = result.model_copy(update={"officer_user_id": selected_id})
        fallback = "NONE" if selected else "NO_ELIGIBLE_RECIPIENT"
        return RoutingAgentOutput(recommendation=recommendation, designation=designation,
            designation_role_id=designation_role_id, recipient_role_code=recipient_role,
            fallback_reason=fallback)
