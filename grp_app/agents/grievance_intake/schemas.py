from typing import Literal

from pydantic import Field

from grp_app.agents.base import AgentOutput


class IntakeResult(AgentOutput):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=1000)
    category: str | None = Field(max_length=150)
    subcategory: str | None = Field(max_length=150)
    language: Literal["en", "te", "mixed", "unknown"]
    location_clues: list[str] = Field(
        max_length=10,
        description="Source-supported geographic place, address or distinctive landmark clues; do not infer a location.",
    )
    explicit_location: bool = Field(
        description="True only when the source gives a geographic place, address or distinctive landmark that can help locate the incident; a generic road, pipe or building alone is not a location.",
    )
    uncertainty: list[str] = Field(max_length=10)
