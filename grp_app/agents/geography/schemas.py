from typing import Literal

from pydantic import Field

from grp_app.agents.base import AgentOutput


class GeographyResult(AgentOutput):
    location_id: int | None = Field(gt=0)
    source: Literal["explicit", "registered_assumption", "unresolved"]
    evidence: str = Field(min_length=1, max_length=500)
    uncertainty: list[str] = Field(max_length=10)
