"""Shared invocation boundary for independently registered specialists."""

from pydantic import BaseModel, ConfigDict

from pathlib import Path

from grp_app.agents.contracts import AgentDefinition, AgentInvocation
from grp_app.agents.investigation import AgentInvestigator


class AgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Agent:
    name: str
    description: str
    capabilities: tuple[str, ...]
    output_type: type[AgentOutput]
    max_tool_calls = 20
    instruction_directory: Path
    skill_file: str
    permitted_tools: frozenset[str] = frozenset()

    @classmethod
    def definition(cls) -> AgentDefinition:
        return AgentDefinition(cls.name, cls.description, cls.capabilities, cls.permitted_tools)

    @classmethod
    def observe(cls, name, value, observed):
        """Agents without investigation tools produce no observed identifiers."""

    @classmethod
    def instructions(cls) -> str:
        prompt = (cls.instruction_directory / "prompts" / "system.md").read_text(encoding="utf-8")
        skill = (cls.instruction_directory / "skills" / cls.skill_file).read_text(encoding="utf-8")
        return prompt + "\n" + skill

    def __init__(self, provider, tools):
        self.provider, self.tools = provider, tools

    async def invoke(self, context, scope, prior, budget):
        invocation = AgentInvocation(context, scope, tuple(prior), budget)
        scoped = self.tools.for_agent(self.name, invocation.scope, self.max_tool_calls)
        if scoped.names() != self.permitted_tools:
            raise ValueError("Agent tool declaration does not match enforced permissions")
        return await AgentInvestigator(self.provider).investigate(
            invocation.context,
            self.name,
            scoped,
            list(invocation.prior),
            invocation.budget,
            self.output_type,
            instructions=self.instructions(),
        )
