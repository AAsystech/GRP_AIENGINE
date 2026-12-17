from __future__ import annotations

import json

from grp_app.ai.nodes.intake import validate_input
from grp_app.ai.prompts.processing import PROMPT_VERSION, SYSTEM
from grp_app.ai.schemas import CaseProcessingRecommendation
from grp_app.ai.states import ProcessingState
from grp_app.providers import OpenRouterClient, ProviderError
from typing import Literal


def make_case_recommendation_node(client: OpenRouterClient, model: str, allowed_providers: list[str],
                                 system_prompt: str | None = None):
    def recommend(state: ProcessingState) -> ProcessingState:
        narrative = validate_input(state.get("narrative", ""))
        references = {
            "confirmed_title": state.get("title", ""),
            "citizen_confirmed_summary": state.get("summary", ""),
            "citizen_confirmed_category_id": state.get("category_id"),
            "citizen_confirmed_location_area_id": state.get("location_area_id"),
            "language": state.get("language", "en"),
            "active_department_candidates": state.get("departments", []),
            "eligible_staff_candidates": state.get("officers", []),
            "related_grievance_candidates": state.get("related_cases", []),
        }
        result = client.structured_chat(model, [
            {"role": "system", "content": system_prompt or SYSTEM},
            {"role": "user", "content": json.dumps({
                "registered_grievance": narrative,
                "database_context": references,
                "prompt_version": state.get("prompt_version", PROMPT_VERSION),
            }, ensure_ascii=False)},
        ], CaseProcessingRecommendation, allowed_providers)
        department_ids = {int(item["id"]) for item in state.get("departments", []) if "id" in item}
        officer_ids = {int(item["user_id"]) for item in state.get("officers", []) if "user_id" in item}
        related_ids = {int(item["ticket_id"]) for item in state.get("related_cases", []) if "ticket_id" in item}
        if result.lead_department_id is not None and result.lead_department_id not in department_ids:
            raise ProviderError("OpenRouter selected a department outside the supplied reference data", category="invalid_reference")
        if any(item not in department_ids for item in result.supporting_department_ids):
            raise ProviderError("OpenRouter selected a department outside the supplied reference data", category="invalid_reference")
        if result.officer_user_id is not None and result.officer_user_id not in officer_ids:
            raise ProviderError("OpenRouter selected an officer outside the supplied eligible candidates", category="invalid_reference")
        if any(item not in related_ids for item in result.related_ticket_ids):
            raise ProviderError("OpenRouter selected a grievance outside the supplied candidates", category="invalid_reference")
        return {"result": result, "processing_status": "RECOMMENDED"}
    return recommend


def recommendation_outcome(state: ProcessingState) -> Literal["review", "ready"]:
    result = state.get("result")
    return "review" if result and result.requires_human_review else "ready"


def mark_human_review_required(_: ProcessingState) -> ProcessingState:
    return {"processing_status": "HUMAN_REVIEW_REQUIRED"}


def mark_recommendation_ready(_: ProcessingState) -> ProcessingState:
    return {"processing_status": "RECOMMENDATION_READY"}
