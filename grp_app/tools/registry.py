from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, TypeVar

from pydantic import BaseModel

InputT = TypeVar("InputT", bound=BaseModel)
OutputT = TypeVar("OutputT", bound=BaseModel)


class ToolError(ValueError):
    """A controlled tool registration, permission, or contract failure."""


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    execute: Callable[[BaseModel], BaseModel]


class ToolRegistry:
    """Central registry that checks every invocation against an agent allowlist."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if not definition.name or definition.name in self._tools:
            raise ToolError("duplicate or empty tool name")
        self._tools[definition.name] = definition

    def names(self) -> frozenset[str]:
        return frozenset(self._tools)

    def invoke(self, agent_id: str, allowed_tools: frozenset[str], name: str,
               payload: BaseModel) -> BaseModel:
        if name not in allowed_tools:
            raise ToolError("agent is not allowed to invoke this tool")
        definition = self._tools.get(name)
        if definition is None:
            raise ToolError("tool is not registered")
        validated = definition.input_model.model_validate(payload.model_dump())
        result = definition.execute(validated)
        return definition.output_model.model_validate(result.model_dump())


def build_shared_tool_registry() -> ToolRegistry:
    """Construct the explicitly trusted tool catalog; data access is injected per run."""
    from grp_app.tools.grievance import (
        CandidateQuery, CandidateResults, Departments, GrievanceCandidates,
        candidate_tool, department_tool,
    )

    registry = ToolRegistry()
    registry.register(ToolDefinition("get_departments", Departments, Departments, department_tool))
    registry.register(ToolDefinition("get_issue_categories", GrievanceCandidates,
                                     CandidateResults, candidate_tool))
    registry.register(ToolDefinition("find_eligible_employees", CandidateQuery,
                                     CandidateResults, candidate_tool))
    registry.register(ToolDefinition("search_geography", CandidateQuery,
                                     CandidateResults, candidate_tool))
    registry.register(ToolDefinition("get_approved_policies", CandidateQuery,
                                     CandidateResults, candidate_tool))
    registry.register(ToolDefinition("find_related_grievances", CandidateQuery,
                                     CandidateResults, candidate_tool))
    return registry
