from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from grp_app.ai.schemas import CaseProcessingRecommendation, IntakeUnderstanding, ProposedAction


class IntakeAgentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    narrative: str = Field(min_length=1, max_length=10000)
    language: Literal["en", "te"]
    categories: list[dict[str, object]] = Field(default_factory=list, max_length=100)
    location_candidates: list[dict[str, object]] = Field(default_factory=list, max_length=100)


class IntakeAgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    understanding: IntakeUnderstanding
    # Clarification is deliberately never exposed as a citizen workflow step.


class GeographyAgentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    narrative: str = Field(min_length=1, max_length=10000)
    location_query: str | None = Field(default=None, max_length=160)
    registered_area_ids: list[int] = Field(default_factory=list, max_length=10)
    candidates: list[dict[str, object]] = Field(default_factory=list, max_length=100)


class GeographyAgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected_area_id: int | None = Field(default=None, gt=0)
    source: Literal["AI_EXTRACTED", "REGISTERED_ADDRESS_DEFAULT", "UNRESOLVED"]
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertainty_codes: list[Literal["NO_MATCH", "AMBIGUOUS", "LOW_CONFIDENCE"]] = Field(
        default_factory=list, max_length=3
    )


class RoutingAgentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    narrative: str = Field(min_length=1, max_length=10000)
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(default="", max_length=1000)
    category_id: int | None = Field(default=None, gt=0)
    location_area_id: int | None = Field(default=None, gt=0)
    language: Literal["en", "te"]
    departments: list[dict[str, object]] = Field(default_factory=list, max_length=50)
    eligible_staff: list[dict[str, object]] = Field(default_factory=list, max_length=100)
    related_cases: list[dict[str, object]] = Field(default_factory=list, max_length=100)


class RoutingAgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recommendation: CaseProcessingRecommendation
    designation: str | None = Field(default=None, max_length=120)
    designation_role_id: int | None = Field(default=None, gt=0)
    recipient_role_code: Literal["OFFICER", "SUPERVISOR"] | None = None
    fallback_reason: Literal[
        "NONE", "NO_ELIGIBLE_RECIPIENT", "NO_CONFIGURED_INTAKE", "JURISDICTION_UNAVAILABLE"
    ] = "NONE"


class ResolutionPlanningInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=1000)
    language: Literal["en", "te"]
    department_candidates: list[dict[str, object]] = Field(default_factory=list, max_length=50)
    policy_context: list[dict[str, object]] = Field(default_factory=list, max_length=25)


class ResolutionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposed_actions: list[ProposedAction] = Field(default_factory=list, max_length=8)
    uncertainty_codes: list[Literal["POLICY_NOT_PROVIDED", "INSUFFICIENT_INFORMATION"]] = Field(
        default_factory=list, max_length=2
    )


class SupervisorPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delegations: list[
        Literal["grievance_intake", "geography", "routing_assignment", "resolution_planning"]
    ] = Field(max_length=4)
    completion_reason: Literal[
        "ALL_REQUIRED_WORK", "REUSE_PERSISTED_RESULT", "WAITING_FOR_INPUT", "BOUNDED_LIMIT"
    ]


class GlobalWorkflowState(BaseModel):
    """Minimal global state; raw provider reasoning and credentials are excluded."""

    model_config = ConfigDict(extra="forbid")
    workflow_id: str = Field(min_length=1, max_length=100)
    correlation_id: str = Field(min_length=1, max_length=80)
    ticket_id: int = Field(gt=0)
    required_agents: list[str] = Field(default_factory=list, max_length=4)
    completed_agents: list[str] = Field(default_factory=list, max_length=4)
    delegation_count: int = Field(default=0, ge=0, le=4)
    processing_status: Literal["PENDING", "RUNNING", "COMPLETE", "REVIEW_REQUIRED", "FAILED"] = (
        "PENDING"
    )
