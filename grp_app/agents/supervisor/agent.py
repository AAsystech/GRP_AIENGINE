from __future__ import annotations

import json
import logging
from pathlib import Path
import re
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel
from typing_extensions import TypedDict

from grp_app.agents.contracts import (
    GeographyAgentInput, GlobalWorkflowState, IntakeAgentInput,
    ResolutionPlanningInput, RoutingAgentInput, SupervisorPlan,
)
from grp_app.agents.registry_core import AgentCard, AgentError, AgentRegistry, AgentToolAccess
from grp_app.providers import OpenRouterClient

logger = logging.getLogger("uvicorn.error")


def _failure_markers(exc: Exception) -> tuple[str, str]:
    error_type = type(exc).__name__
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,63}", error_type):
        error_type = "unknown"
    original = getattr(exc, "orig", None)
    sqlstate = getattr(original, "sqlstate", None) or getattr(exc, "sqlstate", None)
    if not isinstance(sqlstate, str) or not re.fullmatch(r"[0-9A-Z]{5}", sqlstate):
        sqlstate = "unavailable"
    return error_type, sqlstate


class SupervisorState(TypedDict, total=False):
    global_state: dict[str, Any]
    inputs: dict[str, Any]
    results: dict[str, dict[str, Any]]
    supervisor_executions: list[dict[str, Any]]
    plan: dict[str, Any]
    error: str
    planning_calls: int
    input_factory: Callable[[str, dict[str, dict[str, Any]]], BaseModel]
    result_handler: Callable[[str, BaseModel], None]


class SupervisorAgent:
    card = AgentCard.model_validate_json(Path(__file__).with_name("agent_card.json").read_text(encoding="utf-8"))
    input_model = GlobalWorkflowState
    output_model = SupervisorPlan

    def __init__(self, client: OpenRouterClient, model: str, providers: list[str],
                 registry: AgentRegistry) -> None:
        self.client, self.model, self.providers, self.registry = client, model, providers, registry
        self.graph = self._build_graph()

    def invoke(self, payload: BaseModel, tools: AgentToolAccess) -> SupervisorPlan:
        # A supervisor invocation returns a bounded plan. The graph runner below
        # applies that plan through the trusted registry and capability-specific
        # projections; model output never selects Python code or tool names.
        state = GlobalWorkflowState.model_validate(payload)
        return tools.structured_chat(self.client, self.model, [
            {"role": "system", "content": (Path(__file__).parent / "prompts" / "system.md").read_text(encoding="utf-8")},
            {"role": "user", "content": json.dumps({"workflow": state.workflow_id,
                "required_specialists": state.required_agents,
                "completed_specialists": state.completed_agents,
                "remaining_delegation_budget": 4 - state.delegation_count}, ensure_ascii=False)},
        ], SupervisorPlan, self.providers)

    def run(self, state: GlobalWorkflowState, inputs: dict[str, BaseModel], *,
            input_factory: Callable[[str, dict[str, dict[str, Any]]], BaseModel] | None = None,
            result_handler: Callable[[str, BaseModel], None] | None = None) -> dict[str, Any]:
        allowed = {"grievance_intake", "geography", "routing_assignment", "resolution_planning"}
        if set(state.required_agents) - allowed or set(inputs) - allowed:
            raise AgentError("workflow requested an unsupported specialist")
        if not set(state.required_agents).issubset(inputs):
            raise AgentError("a required specialist has no typed input")
        return self.graph.invoke({"global_state": state.model_dump(),
                                  "inputs": {key: value.model_dump() for key, value in inputs.items()},
                                  "results": {}, "supervisor_executions": [], "input_factory": input_factory,
                                  "result_handler": result_handler})

    def _build_graph(self):
        graph = StateGraph(SupervisorState)
        graph.add_node("create_plan", self._plan_node)
        graph.add_node("delegate_specialists", self._delegate_node)
        graph.add_node("evaluate_results", self._evaluate_node)
        graph.add_edge(START, "create_plan")
        graph.add_edge("create_plan", "delegate_specialists")
        graph.add_edge("delegate_specialists", "evaluate_results")
        graph.add_conditional_edges("evaluate_results", self._next, {"plan": "create_plan", "done": END})
        return graph.compile()

    def _plan_node(self, state: SupervisorState) -> SupervisorState:
        global_state = GlobalWorkflowState.model_validate(state["global_state"])
        planning_calls = int(state.get("planning_calls", 0))
        if planning_calls >= self.card.max_model_calls:
            plan = SupervisorPlan(delegations=[], completion_reason="BOUNDED_LIMIT")
            return {"plan": plan.model_dump(), "planning_calls": planning_calls}
        execution = self.registry.invoke("supervisor", global_state)
        plan = SupervisorPlan.model_validate(execution.output)
        metadata = [*state.get("supervisor_executions", []), {
            "agent_id": execution.agent_id, "elapsed_ms": execution.elapsed_ms,
            "tool_calls": execution.tool_calls, "model_calls": execution.model_calls,
        }]
        return {"plan": plan.model_dump(), "planning_calls": planning_calls + 1,
                "supervisor_executions": metadata}

    def _delegate_node(self, state: SupervisorState) -> SupervisorState:
        global_state = GlobalWorkflowState.model_validate(state["global_state"])
        results = dict(state.get("results", {}))
        plan = SupervisorPlan.model_validate(state["plan"])
        made_progress = False
        dependency_order = ["grievance_intake", "geography", "routing_assignment", "resolution_planning"]
        for agent_id in sorted(plan.delegations, key=dependency_order.index):
            if agent_id not in global_state.required_agents or agent_id in results:
                continue
            dependency = {"geography": "grievance_intake", "routing_assignment": "geography",
                          "resolution_planning": "routing_assignment"}.get(agent_id)
            if dependency and dependency in global_state.required_agents and results.get(dependency, {}).get("status") != "COMPLETE":
                continue
            try:
                implementation = self.registry.get(agent_id)
                factory = state.get("input_factory")
                raw_input = factory(agent_id, results) if factory else state["inputs"][agent_id]
                payload = implementation.input_model.model_validate(raw_input)
                if agent_id == "routing_assignment" and "grievance_intake" in results:
                    intake = results["grievance_intake"].get("output", {}).get("understanding", {})
                    payload = payload.model_copy(update={"title": intake.get("subject", payload.title),
                        "summary": intake.get("summary", payload.summary),
                        "category_id": intake.get("issue_category_id") or payload.category_id})
                if agent_id == "resolution_planning":
                    updates = {}
                    if "grievance_intake" in results:
                        intake = results["grievance_intake"].get("output", {}).get("understanding", {})
                        updates.update(title=intake.get("subject"), summary=intake.get("summary"))
                    if "routing_assignment" in results:
                        route = results["routing_assignment"].get("output", {}).get("recommendation", {})
                        updates["department_candidates"] = [item for item in payload.department_candidates
                            if item.get("id") == route.get("lead_department_id")]
                    if updates:
                        payload = payload.model_copy(update=updates)
                execution = self.registry.invoke(agent_id, payload)
            except Exception as exc:
                cause = exc.__cause__ if isinstance(exc.__cause__, Exception) else exc
                error_type, sqlstate = _failure_markers(cause)
                logger.warning("grievance correlation_id=%s operation=agent_invoke agent_id=%s category=failed error_type=%s sqlstate=%s",
                               global_state.correlation_id, agent_id, error_type, sqlstate)
                # Do not persist model errors, prompt content, or tool output here.
                results[agent_id] = {"status": "FAILED"}
                made_progress = True
                continue
            results[agent_id] = {"status": "COMPLETE", "output": execution.output.model_dump(),
                                 "elapsed_ms": execution.elapsed_ms, "tool_calls": execution.tool_calls,
                                 "model_calls": execution.model_calls}
            handler = state.get("result_handler")
            if handler:
                try:
                    handler(agent_id, execution.output)
                except Exception as exc:
                    error_type, sqlstate = _failure_markers(exc)
                    logger.warning("grievance correlation_id=%s operation=agent_result_persist agent_id=%s category=failed error_type=%s sqlstate=%s",
                                   global_state.correlation_id, agent_id, error_type, sqlstate)
                    results[agent_id] = {"status": "FAILED"}
            made_progress = True
        completed = [agent for agent in global_state.required_agents if results.get(agent, {}).get("status") == "COMPLETE"]
        attempts = len(results)
        planning_calls = int(state.get("planning_calls", 0))
        next_status = "RUNNING" if planning_calls < self.card.max_model_calls else "REVIEW_REQUIRED"
        global_state = global_state.model_copy(update={"completed_agents": completed,
                                                       "delegation_count": min(4, attempts),
                                                       "processing_status": "RUNNING" if made_progress or len(completed) < len(global_state.required_agents) and next_status == "RUNNING" else "REVIEW_REQUIRED"})
        return {"global_state": global_state.model_dump(), "results": results}

    def _evaluate_node(self, state: SupervisorState) -> SupervisorState:
        global_state = GlobalWorkflowState.model_validate(state["global_state"])
        results = state.get("results", {})
        if all(results.get(agent, {}).get("status") == "COMPLETE" for agent in global_state.required_agents):
            status = "COMPLETE"
        elif global_state.delegation_count >= 4 or int(state.get("planning_calls", 0)) >= self.card.max_model_calls:
            status = "REVIEW_REQUIRED"
        else:
            status = global_state.processing_status
        return {"global_state": global_state.model_copy(update={"processing_status": status}).model_dump()}

    @staticmethod
    def _next(state: SupervisorState) -> str:
        status = GlobalWorkflowState.model_validate(state["global_state"]).processing_status
        return "plan" if status == "RUNNING" else "done"


def specialist_input_map(*, intake: IntakeAgentInput, geography: GeographyAgentInput,
                         routing: RoutingAgentInput, planning: ResolutionPlanningInput) -> dict[str, BaseModel]:
    return {"grievance_intake": intake, "geography": geography,
            "routing_assignment": routing, "resolution_planning": planning}
