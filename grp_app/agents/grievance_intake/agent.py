from pathlib import Path

from grp_app.agents.base import Agent
from grp_app.agents.grievance_intake.schemas import IntakeResult


class GrievanceIntakeAgent(Agent):
    instruction_directory = Path(__file__).parent
    skill_file = "understanding.md"
    permitted_tools = frozenset()
    name = "grievance_intake"
    description = "Understand and classify a grievance without assigning it."
    capabilities = ("multilingual_understanding", "issue_extraction", "classification")
    output_type = IntakeResult
    max_tool_calls = 0
