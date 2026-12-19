from pathlib import Path


from grp_app.tools.registry import LOCATION_TOOLS
from grp_app.agents.base import Agent
from grp_app.agents.routing_assignment.schemas import RoutingResult


class RoutingAssignmentAgent(Agent):
    instruction_directory = Path(__file__).parent
    skill_file = "selection.md"
    permitted_tools = LOCATION_TOOLS | {
        "list_departments",
        "get_department_details",
        "list_designations",
        "search_employees",
        "get_employee_details",
        "get_employee_jurisdiction",
    }
    name = "routing_assignment"
    description = "Investigate an appropriate department and eligible official."
    capabilities = ("department_identification", "employee_discovery", "jurisdiction_analysis")
    output_type = RoutingResult

    @classmethod
    def observe(cls, name, value, observed):
        from .graph import observe

        observe(name, value, observed)

    async def invoke(self, context, scope, prior, budget):
        from .graph import run_graph

        return await run_graph(self, context, scope, prior, budget)
