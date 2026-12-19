"""Shared contracts for scoped agent invocation and declared capabilities."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from grp_app.providers.openrouter import CallBudget, CertifiedFinding, GrievanceContext
    from grp_app.tools.registry import ToolContext


@dataclass(frozen=True)
class AgentInvocation:
    context: "GrievanceContext" = field(repr=False)
    scope: "ToolContext"
    prior: tuple["CertifiedFinding", ...] = field(repr=False)
    budget: "CallBudget" = field(repr=False)


@dataclass(frozen=True)
class AgentDefinition:
    name: str
    description: str
    capabilities: tuple[str, ...]
    permitted_tools: frozenset[str]
