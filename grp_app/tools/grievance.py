from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class CandidateQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidates: list[dict[str, object]] = Field(default_factory=list, max_length=100)
    query: str = Field(default="", max_length=500)


class CandidateResults(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidates: list[dict[str, object]] = Field(default_factory=list, max_length=100)


class GrievanceCandidates(CandidateQuery):
    pass


class Departments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidates: list[dict[str, object]] = Field(default_factory=list, max_length=50)


def candidate_tool(payload: CandidateQuery) -> CandidateResults:
    # Candidates are already loaded by an authorized application service. This
    # tool only narrows that bounded result; it cannot query arbitrary records.
    query_parts = [part.casefold() for part in payload.query.split() if part]
    values = payload.candidates
    if query_parts:
        values = [
            item
            for item in values
            if all(
                token in " ".join(str(value) for value in item.values()).casefold()
                for token in query_parts
            )
        ]
    return CandidateResults(candidates=values[:100])


def department_tool(payload: Departments) -> Departments:
    return payload
