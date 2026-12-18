from grp_app.agents.base import Agent
from grp_app.agents.supervisor.schemas import SupervisorDecision


class SupervisorAgent(Agent):
    name = "supervisor"
    description = "Choose, evaluate and finalize bounded specialist delegations."
    capabilities = ("workflow_orchestration",)
    output_type = SupervisorDecision
    max_tool_calls = 0
