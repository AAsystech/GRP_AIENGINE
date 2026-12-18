from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from grp_app.tools.registry import ToolRegistry

_CARD_ROOT = Path(__file__).resolve().parent
_SUPPORTED_CAPABILITIES = {
    "workflow_orchestration",
    "grievance_understanding",
    "issue_category_identification",
    "location_resolution",
    "registered_address_fallback",
    "department_identification",
    "designation_recommendation",
    "employee_selection",
    "supervisor_fallback",
    "resolution_planning",
    "evidence_recommendation",
}


class AgentError(ValueError):
    """Controlled registry, permission, schema, or invocation failure."""


class AgentCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    name: str = Field(min_length=1, max_length=120)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str = Field(min_length=1, max_length=500)
    capabilities: list[str] = Field(min_length=1, max_length=12)
    allowed_tools: list[str] = Field(max_length=12)
    input_schema: str
    output_schema: str
    max_tool_calls: int = Field(ge=0, le=20)
    max_model_calls: int = Field(ge=0, le=5)
    timeout_seconds: int = Field(ge=1, le=120)


class AgentImplementation(Protocol):
    card: AgentCard
    input_model: type[BaseModel]
    output_model: type[BaseModel]

    def invoke(self, payload: BaseModel, tools: "AgentToolAccess") -> BaseModel: ...


class AgentToolAccess:
    def __init__(
        self,
        agent_id: str,
        allowed: frozenset[str],
        registry: ToolRegistry,
        maximum: int,
        max_model_calls: int,
    ) -> None:
        self.agent_id, self.allowed, self.registry = agent_id, allowed, registry
        self.maximum = maximum
        self.calls = 0
        self.max_model_calls = max_model_calls
        self.model_calls = 0

    def invoke(self, name: str, payload: BaseModel) -> BaseModel:
        self.calls += 1
        if self.calls > self.maximum:
            raise AgentError("agent tool-call limit exceeded")
        try:
            return self.registry.invoke(self.agent_id, self.allowed, name, payload)
        except ValueError as exc:
            raise AgentError(str(exc)) from None

    def structured_chat(self, client, *args, **kwargs):
        self.model_calls += 1
        if self.model_calls > self.max_model_calls:
            raise AgentError("agent model-call limit exceeded")
        return client.structured_chat(*args, **kwargs)

    def bounded_client(self, client):
        access = self

        class Client:
            def structured_chat(self, *args, **kwargs):
                return access.structured_chat(client, *args, **kwargs)

        return Client()


@dataclass(frozen=True)
class AgentExecution:
    output: BaseModel
    agent_id: str
    elapsed_ms: int
    tool_calls: int
    model_calls: int


class AgentRegistry:
    def __init__(self, tools: ToolRegistry) -> None:
        self.tools = tools
        self._agents: dict[str, AgentImplementation] = {}

    def register(self, implementation: AgentImplementation) -> None:
        card = implementation.card
        if card.id in self._agents:
            raise AgentError("duplicate agent id")
        if set(card.allowed_tools) - self.tools.names():
            raise AgentError("agent card references an unregistered tool")
        if set(card.capabilities) - _SUPPORTED_CAPABILITIES:
            raise AgentError("agent card declares an unsupported capability")
        if (
            card.input_schema != implementation.input_model.__name__
            or card.output_schema != implementation.output_model.__name__
        ):
            raise AgentError("agent card schema does not match implementation")
        card_path = _CARD_ROOT / card.id / "agent_card.json"
        if not card_path.is_file():
            raise AgentError("agent card is missing")
        declared = AgentCard.model_validate_json(card_path.read_text(encoding="utf-8"))
        if declared != card:
            raise AgentError("agent card does not match trusted implementation")
        self._agents[card.id] = implementation

    def get(self, agent_id: str) -> AgentImplementation:
        try:
            return self._agents[agent_id]
        except KeyError:
            raise AgentError("agent is not registered") from None

    def by_capability(self, capability: str) -> tuple[AgentImplementation, ...]:
        return tuple(
            agent for agent in self._agents.values() if capability in agent.card.capabilities
        )

    def invoke(self, agent_id: str, payload: BaseModel) -> AgentExecution:
        agent = self.get(agent_id)
        if not isinstance(payload, agent.input_model):
            try:
                payload = agent.input_model.model_validate(payload.model_dump())
            except Exception:
                raise AgentError("agent input schema validation failed") from None
        access = AgentToolAccess(
            agent_id,
            frozenset(agent.card.allowed_tools),
            self.tools,
            agent.card.max_tool_calls,
            agent.card.max_model_calls,
        )
        started = time.monotonic()
        try:
            output = agent.invoke(payload, access)
            validated = agent.output_model.model_validate(output.model_dump())
        except AgentError:
            raise
        except Exception as exc:
            # Keep the cause only for sanitized, typed diagnostics at the
            # Supervisor boundary; its message may contain citizen content.
            raise AgentError("agent invocation failed") from exc
        elapsed = int((time.monotonic() - started) * 1000)
        if elapsed > agent.card.timeout_seconds * 1000:
            raise AgentError("agent execution limit exceeded")
        return AgentExecution(validated, agent_id, elapsed, access.calls, access.model_calls)


def validate_agent_cards() -> list[str]:
    identifiers = [
        "supervisor",
        "grievance_intake",
        "geography",
        "routing_assignment",
        "resolution_planning",
    ]
    cards = [
        AgentCard.model_validate_json(
            (_CARD_ROOT / identifier / "agent_card.json").read_text(encoding="utf-8")
        )
        for identifier in identifiers
    ]
    if len({card.id for card in cards}) != len(cards):
        raise AgentError("duplicate agent identifier")
    for identifier, card in zip(identifiers, cards):
        if card.id != identifier:
            raise AgentError("agent card identifier mismatch")
    return identifiers
