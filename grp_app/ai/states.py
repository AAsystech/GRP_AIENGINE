from __future__ import annotations

from typing import Literal, TypedDict

from grp_app.ai.schemas import CaseProcessingRecommendation, IntakeUnderstanding, SpeechResult


class IntakeState(TypedDict, total=False):
    correlation_id: str
    intake_id: str
    text: str
    audio: bytes
    audio_format: str
    language_hint: Literal["en", "te"] | None
    categories: list[dict[str, object]]
    locations: list[dict[str, object]]
    clarification_history: list[dict[str, str]]
    prompt_version: str
    result: IntakeUnderstanding
    transcript: str
    processing_status: str
    retry_count: int
    error_code: str


class ProcessingState(TypedDict, total=False):
    correlation_id: str
    ticket_id: int
    narrative: str
    title: str
    summary: str
    category_id: int | None
    location_area_id: int | None
    language: Literal["en", "te"]
    departments: list[dict[str, object]]
    officers: list[dict[str, object]]
    related_cases: list[dict[str, object]]
    result: CaseProcessingRecommendation
    prompt_version: str
    processing_status: str
    retry_count: int
    error_code: str


class SpeechState(TypedDict, total=False):
    correlation_id: str
    text: str
    result: SpeechResult
    error_code: str
