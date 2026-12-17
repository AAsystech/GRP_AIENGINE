from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from grp_app.agents.contracts import (
    GeographyAgentInput, GeographyAgentOutput, GlobalWorkflowState,
    IntakeAgentInput, ResolutionPlanningInput, RoutingAgentInput, RoutingAgentOutput,
)
from grp_app.agents.registry import build_grievance_agents
from grp_app.ai.schemas import CaseProcessingRecommendation, IntakeUnderstanding


@dataclass(frozen=True)
class SupervisedCaseResult:
    recommendation: CaseProcessingRecommendation
    recipient_role_code: str | None
    designation_role_id: int | None


def run_case_processing_agents(*, client, models: dict[str, str], providers: list[str],
                               correlation_id: str, ticket_id: int, narrative: str,
                               title: str, summary: str, category_id: int | None,
                               location_area_id: int | None, language: str,
                               context: dict[str, object],
                               geography_loader: Callable[[str | None], tuple[list[dict[str, object]], list[int]]] | None = None,
                               route_context_loader: Callable[[], dict[str, object]] | None = None,
                               result_handler: Callable[[str, object], None] | None = None,
                               metadata_handler: Callable[[list[dict[str, object]]], None] | None = None,
                               reuse_intake: bool = False) -> SupervisedCaseResult:
    """Invoke independent specialist agents through the bounded Supervisor graph."""
    registry, supervisor = build_grievance_agents(client, models, providers)
    categories = context.get("categories") or []
    departments = context.get("departments") or []
    staff = context.get("officers") or []
    related = context.get("related_cases") or []
    required = ["routing_assignment", "resolution_planning"]
    if not reuse_intake:
        required.insert(0, "grievance_intake")
    if location_area_id is None:
        required.insert(1, "geography")
    safe_categories = categories if isinstance(categories, list) else []
    safe_departments = departments if isinstance(departments, list) else []
    safe_staff = staff if isinstance(staff, list) else []
    safe_related = related if isinstance(related, list) else []
    cached_intake = IntakeUnderstanding(language=language, subject=title or "Citizen grievance",
        summary=summary or narrative[:900], clarification_question=None, uncertainty=None,
        issue_category_id=category_id, location_query=None)
    intake = IntakeAgentInput(narrative=narrative, language=language, categories=safe_categories)
    geo = GeographyAgentInput(narrative=narrative)
    routing = RoutingAgentInput(narrative=narrative, title=title or "Citizen grievance",
        summary=summary or "", category_id=category_id, location_area_id=location_area_id,
        language=language, departments=safe_departments, eligible_staff=safe_staff, related_cases=safe_related)
    planning = ResolutionPlanningInput(title=title or "Citizen grievance", summary=summary or narrative[:900],
        language=language, department_candidates=safe_departments)
    inputs = {"routing_assignment": routing, "resolution_planning": planning}
    if not reuse_intake:
        inputs["grievance_intake"] = intake
    if "geography" in required:
        inputs["geography"] = geo

    def prior_intake(results: dict[str, dict[str, object]]) -> IntakeUnderstanding:
        raw = results.get("grievance_intake", {}).get("output", {}).get("understanding")
        return IntakeUnderstanding.model_validate(raw) if raw else cached_intake

    def make_input(agent_id: str, results: dict[str, dict[str, object]]):
        understanding = prior_intake(results)
        if agent_id == "geography":
            if geography_loader is None:
                raise ValueError("authoritative geography service unavailable")
            candidates, registered = geography_loader(understanding.location_query)
            return GeographyAgentInput(narrative=narrative, location_query=understanding.location_query,
                registered_area_ids=registered, candidates=candidates)
        if agent_id == "routing_assignment":
            current = route_context_loader() if route_context_loader else context
            area_id = current.get("incident_area_id", location_area_id)
            geo_result = results.get("geography", {}).get("output", {})
            if area_id is None and geo_result.get("selected_area_id"):
                area_id = geo_result["selected_area_id"]
            return RoutingAgentInput(narrative=narrative, title=understanding.subject,
                summary=understanding.summary, category_id=understanding.issue_category_id or category_id,
                location_area_id=area_id, language=language,
                departments=current.get("departments", safe_departments),
                eligible_staff=current.get("officers", safe_staff),
                related_cases=current.get("related_cases", safe_related))
        if agent_id == "resolution_planning":
            route_result = results.get("routing_assignment", {}).get("output", {}).get("recommendation", {})
            dept_id = route_result.get("lead_department_id")
            options = [item for item in safe_departments if item.get("id") == dept_id]
            return ResolutionPlanningInput(title=understanding.subject, summary=understanding.summary,
                language=language, department_candidates=options)
        return intake

    state = GlobalWorkflowState(workflow_id=f"CASE_PROCESSING:{ticket_id}",
        correlation_id=correlation_id, ticket_id=ticket_id, required_agents=required)
    def handle(agent_id: str, output: object) -> None:
        if result_handler:
            result_handler(agent_id, output)
    result = supervisor.run(state, inputs, input_factory=make_input, result_handler=handle)
    if metadata_handler:
        metadata_handler(result.get("supervisor_executions", []) + [
            {"agent_id": agent_id, "elapsed_ms": agent_result.get("elapsed_ms", 0),
             "tool_calls": agent_result.get("tool_calls", 0), "model_calls": agent_result.get("model_calls", 0)}
            for agent_id, agent_result in result.get("results", {}).items()
            if agent_result.get("status") == "COMPLETE"
        ])
    completed = result.get("results", {})
    if any(completed.get(agent, {}).get("status") != "COMPLETE" for agent in required):
        raise ValueError("supervised grievance workflow requires internal review")
    route_agent_output = RoutingAgentOutput.model_validate(completed["routing_assignment"]["output"])
    route = route_agent_output.recommendation.model_dump()
    actions = completed["resolution_planning"]["output"]["proposed_actions"]
    route_model = CaseProcessingRecommendation.model_validate({**route, "proposed_actions": actions})
    return SupervisedCaseResult(
        recommendation=route_model,
        recipient_role_code=route_agent_output.recipient_role_code,
        designation_role_id=route_agent_output.designation_role_id,
    )
