from __future__ import annotations

from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError
from grp_app.settings import settings


class WorkflowInput(BaseModel):
    text: str = Field(min_length=3, max_length=5000)
    language: Literal["en", "te"]


class WorkflowResult(BaseModel):
    status: Literal["received", "needs_review"]
    official_grievance_created: Literal[False] = False
    language: Literal["en", "te"]
    summary: str = Field(min_length=1, max_length=500)
    category_hint: Literal["water", "roads", "other"]
    provider: Literal["deterministic-mock"]


class State(TypedDict, total=False):
    request: WorkflowInput
    raw_result: dict[str, object]
    result: WorkflowResult


class MockProvider:
    """Local deterministic provider; accepts no external calls or citizen data."""

    def invoke(self, request: WorkflowInput) -> dict[str, object]:
        if settings.mock_provider_mode == "malformed":
            return {"status": "accepted_by_ai", "summary": "", "language": "xx"}
        lower = request.text.casefold()
        category = "water" if any(word in lower for word in ("water", "నీరు", "నీటి")) else (
            "roads" if any(word in lower for word in ("road", "రోడ్డు", "రోడ్లు")) else "other"
        )
        return {
            "status": "needs_review",
            "official_grievance_created": False,
            "language": request.language,
            "summary": request.text[:500],
            "category_hint": category,
            "provider": "deterministic-mock",
        }


def _mock_node(state: State) -> State:
    return {"raw_result": MockProvider().invoke(state["request"])}


def _validate_node(state: State) -> State:
    return {"result": WorkflowResult.model_validate(state["raw_result"])}


def build_graph():
    graph = StateGraph(State)
    graph.add_node("mock_provider", _mock_node)
    graph.add_node("validate", _validate_node)
    graph.add_edge(START, "mock_provider")
    graph.add_edge("mock_provider", "validate")
    graph.add_edge("validate", END)
    return graph.compile()


WORKFLOW = build_graph()


def run_workflow(text: str, language: str) -> WorkflowResult:
    request = WorkflowInput(text=text, language=language)
    try:
        return WORKFLOW.invoke({"request": request})["result"]
    except ValidationError as exc:
        raise ValueError("Workflow provider returned invalid structured output") from exc
