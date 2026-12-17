from __future__ import annotations

import json
from typing import Callable, Literal

from grp_app.ai.prompts.intake import PROMPT_VERSION, SYSTEM
from grp_app.ai.schemas import IntakeUnderstanding
from grp_app.ai.states import IntakeState
from grp_app.providers import OpenRouterClient, ProviderError


def validate_input(value: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 10_000:
        raise ValueError("Invalid intake content")
    return value.strip()


def make_understanding_node(client: OpenRouterClient, model: str, allowed_providers: list[str],
                           system_prompt: str | None = None):
    def understand(state: IntakeState) -> IntakeState:
        narrative = validate_input(state.get("text", ""))
        categories = state.get("categories", [])
        locations = state.get("locations", [])
        context = {
            "language_hint": state.get("language_hint"),
            "database_categories": categories,
            "database_location_candidates": locations,
            "prompt_version": state.get("prompt_version", PROMPT_VERSION),
        }
        result = client.structured_chat(model, [
            {"role": "system", "content": system_prompt or SYSTEM},
            {"role": "user", "content": json.dumps({
                "citizen_narrative": narrative,
                "clarification_history": state.get("clarification_history", []),
                "reference_context": context,
            }, ensure_ascii=False)},
        ], IntakeUnderstanding, allowed_providers)
        category_ids = {int(item["id"]) for item in categories if "id" in item}
        location_ids = {int(item["id"]) for item in locations if "id" in item}
        if result.issue_category_id is not None and result.issue_category_id not in category_ids:
            raise ProviderError("OpenRouter selected a category outside the supplied reference data", category="invalid_reference")
        if any(area_id not in location_ids for area_id in result.location_candidate_ids):
            raise ProviderError("OpenRouter selected a location outside the supplied reference data", category="invalid_reference")
        return {"result": result, "transcript": narrative, "processing_status": "UNDERSTOOD"}
    return understand


def make_transcribe_node(client: OpenRouterClient, model: str, allowed_providers: list[str]):
    def transcribe(state: IntakeState) -> IntakeState:
        transcript = client.transcribe(model, state.get("audio", b""), state.get("audio_format", ""),
                                       state.get("language_hint"), allowed_providers)
        return {"transcript": validate_input(transcript), "processing_status": "TRANSCRIBED"}
    return transcribe


def make_reference_loader_node(reference_loader: Callable[[str, Literal["en", "te"]], tuple[list[dict[str, object]], list[dict[str, object]]]] | None):
    def load(state: IntakeState) -> IntakeState:
        if reference_loader is None:
            return {}
        language = state.get("language_hint") or "en"
        categories, locations = reference_loader(state["transcript"], language)
        return {"categories": categories, "locations": locations}
    return load


def make_interpret_transcript_node(client: OpenRouterClient, model: str, allowed_providers: list[str]):
    understand = make_understanding_node(client, model, allowed_providers)

    def interpret(state: IntakeState) -> IntakeState:
        return understand({**state, "text": state["transcript"]})
    return interpret


def intake_outcome(state: IntakeState) -> Literal["clarification", "ready"]:
    result = state.get("result")
    return "clarification" if result and result.clarification_question else "ready"


def mark_clarification_required(_: IntakeState) -> IntakeState:
    return {"processing_status": "CLARIFICATION_REQUIRED"}


def mark_ready_for_review(_: IntakeState) -> IntakeState:
    return {"processing_status": "READY_FOR_CITIZEN_REVIEW"}
