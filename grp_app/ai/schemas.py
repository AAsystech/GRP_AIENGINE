from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Priority = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class IntakeUnderstanding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["en", "te", "unknown"]
    subject: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=1000)
    clarification_question: str | None = Field(max_length=500)
    uncertainty: str | None = Field(max_length=500)
    confirmed_facts: list[str] = Field(default_factory=list, max_length=12)
    issue_category_id: int | None = Field(default=None, gt=0)
    location_query: str | None = Field(default=None, max_length=160)
    location_candidate_ids: list[int] = Field(default_factory=list, max_length=5)
    priority_recommendation: Priority | None = None
    related_ticket_ids: list[int] = Field(default_factory=list, max_length=5)


class ProposedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=1, max_length=500)
    evidence_to_collect: list[str] = Field(default_factory=list, max_length=5)


class CaseProcessingRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lead_department_id: int | None = Field(default=None, gt=0)
    supporting_department_ids: list[int] = Field(default_factory=list, max_length=5)
    officer_user_id: int | None = Field(default=None, gt=0)
    priority: Priority | None = None
    related_ticket_ids: list[int] = Field(default_factory=list, max_length=5)
    proposed_actions: list[ProposedAction] = Field(default_factory=list, max_length=8)
    citizen_message: str = Field(min_length=1, max_length=1000)
    officer_message: str = Field(min_length=1, max_length=1000)
    requires_human_review: bool
    uncertainty_codes: list[
        Literal[
            "NO_ELIGIBLE_OFFICER",
            "LOCATION_UNRESOLVED",
            "DEPARTMENT_UNCERTAIN",
            "PRIORITY_UNCERTAIN",
            "SENSITIVE_CONTENT",
            "POTENTIAL_DUPLICATE",
            "POLICY_REVIEW_REQUIRED",
        ]
    ] = Field(default_factory=list, max_length=7)


class SpeechResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audio: bytes
    content_type: Literal["audio/mpeg"]
