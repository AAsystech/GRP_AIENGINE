from typing import Literal
from uuid import UUID

from pydantic import Field

from grp_app.agents.base import AgentOutput


class SupervisorDecision(AgentOutput):
    next_action: Literal[
        "grievance_intake", "geography", "routing_assignment", "finalize", "unresolved"
    ]
    reason: str = Field(min_length=1, max_length=500)


class SupervisorRunInput(AgentOutput):
    run_id: UUID
    ticket_id: int = Field(gt=0)


class SupervisorRunOutput(AgentOutput):
    status: Literal["completed"]
    routing_execution_id: UUID
