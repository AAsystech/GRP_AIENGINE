from grp_app.agents.base import Agent
from grp_app.agents.routing_assignment.schemas import RoutingResult


class RoutingAssignmentAgent(Agent):
    name = "routing_assignment"
    description = "Investigate an appropriate department and eligible official."
    capabilities = ("department_identification", "employee_discovery", "jurisdiction_analysis")
    output_type = RoutingResult
