from pathlib import Path


from grp_app.tools.registry import LOCATION_TOOLS
from grp_app.agents.base import Agent
from grp_app.agents.geography.schemas import GeographyResult


class GeographyAgent(Agent):
    instruction_directory = Path(__file__).parent
    skill_file = "investigation.md"
    permitted_tools = LOCATION_TOOLS | {"get_citizen_geography"}
    name = "geography"
    description = "Investigate incident geography using authoritative records."
    capabilities = ("location_discovery", "transliteration", "disambiguation")
    output_type = GeographyResult

    @classmethod
    def observe(cls, name, value, observed):
        from .graph import observe

        observe(name, value, observed)

    async def invoke(self, context, scope, prior, budget):
        from .graph import run_graph

        return await run_graph(self, context, scope, prior, budget)
