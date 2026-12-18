"""Typed registry for the approved Supervisor and three specialists."""

from grp_app.agents.geography.agent import GeographyAgent
from grp_app.agents.geography.schemas import GeographyResult
from grp_app.agents.grievance_intake.agent import GrievanceIntakeAgent
from grp_app.agents.grievance_intake.schemas import IntakeResult
from grp_app.agents.routing_assignment.agent import RoutingAssignmentAgent
from grp_app.agents.routing_assignment.schemas import RoutingResult
from grp_app.agents.supervisor.agent import SupervisorAgent
from grp_app.agents.supervisor.schemas import SupervisorDecision

__all__ = [
    "GeographyResult",
    "IntakeResult",
    "RoutingResult",
    "Stage2Registry",
    "SupervisorDecision",
]

AGENTS = (SupervisorAgent, GrievanceIntakeAgent, GeographyAgent, RoutingAssignmentAgent)


class Stage2Registry:
    def __init__(self, provider, tools):
        self.provider, self.tools = provider, tools
        self._agents = {agent.name: agent(provider, tools) for agent in AGENTS}
        if len(self._agents) != len(AGENTS):
            raise ValueError("Duplicate agent registration")

    def get(self, name):
        try:
            return self._agents[name]
        except KeyError:
            raise ValueError("Unregistered agent") from None

    async def invoke(self, agent, context, scope, prior, budget):
        return await self.get(agent).invoke(context, scope, prior, budget)
