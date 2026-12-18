from typing import Literal

from pydantic import Field

from grp_app.agents.base import AgentOutput


class SupervisorDecision(AgentOutput):
    next_action: Literal[
        "grievance_intake", "geography", "routing_assignment", "finalize", "unresolved"
    ]
    reason: str = Field(min_length=1, max_length=500)
