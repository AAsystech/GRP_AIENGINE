"""Shared invocation boundary for independently registered specialists."""

from pydantic import BaseModel, ConfigDict

from grp_app.agents.investigation import AgentInvestigator


class AgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Agent:
    name: str
    description: str
    capabilities: tuple[str, ...]
    output_type: type[AgentOutput]
    max_tool_calls = 20

    def __init__(self, provider, tools):
        self.provider, self.tools = provider, tools

    async def invoke(self, context, scope, prior, budget):
        return await AgentInvestigator(self.provider).investigate(
            context,
            self.name,
            self.tools.for_agent(self.name, scope, self.max_tool_calls),
            prior,
            budget,
            self.output_type,
        )
