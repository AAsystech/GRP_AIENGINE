from grp_app.agents.contracts import (
    GeographyAgentInput, GeographyAgentOutput, IntakeAgentInput, IntakeAgentOutput,
    ResolutionPlan, ResolutionPlanningInput, RoutingAgentInput, RoutingAgentOutput,
)
from grp_app.agents.geography.agent import GeographyAgent
from grp_app.agents.grievance_intake.agent import GrievanceIntakeAgent
from grp_app.agents.registry_core import AgentRegistry
from grp_app.agents.resolution_planning.agent import ResolutionPlanningAgent
from grp_app.agents.routing_assignment.agent import RoutingAssignmentAgent
from grp_app.agents.supervisor.agent import SupervisorAgent
from grp_app.tools.registry import build_shared_tool_registry

__all__ = ["AgentRegistry", "GeographyAgent", "GrievanceIntakeAgent", "ResolutionPlanningAgent",
           "RoutingAssignmentAgent", "SupervisorAgent", "build_shared_tool_registry"]


def build_grievance_agents(client, models: dict[str, str], providers: list[str]):
    tools = build_shared_tool_registry()
    registry = AgentRegistry(tools)
    registry.register(GrievanceIntakeAgent(client, models["intake"], providers))
    registry.register(GeographyAgent(client, models["geography"], providers))
    registry.register(RoutingAssignmentAgent(client, models["routing"], providers))
    registry.register(ResolutionPlanningAgent(client, models["planning"], providers))
    supervisor = SupervisorAgent(client, models["supervisor"], providers, registry)
    registry.register(supervisor)
    return registry, supervisor
