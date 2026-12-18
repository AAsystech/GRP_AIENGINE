from typing import Literal

from pydantic import Field

from grp_app.agents.base import AgentOutput


class RoutingResult(AgentOutput):
    department_id: int | None = Field(gt=0)
    employee_id: int | None = Field(gt=0)
    unresolved_reason: (
        Literal["LOCATION_UNRESOLVED", "DEPARTMENT_UNRESOLVED", "NO_ELIGIBLE_EMPLOYEE"] | None
    )
    rationale: str = Field(min_length=1, max_length=500)
