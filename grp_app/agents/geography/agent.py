from grp_app.agents.base import Agent
from grp_app.agents.geography.schemas import GeographyResult


class GeographyAgent(Agent):
    name = "geography"
    description = "Investigate incident geography using authoritative records."
    capabilities = ("location_discovery", "transliteration", "disambiguation")
    output_type = GeographyResult
