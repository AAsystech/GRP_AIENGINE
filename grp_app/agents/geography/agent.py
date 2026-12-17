from __future__ import annotations

import json
from pathlib import Path
from pydantic import BaseModel

from grp_app.agents.contracts import GeographyAgentInput, GeographyAgentOutput
from grp_app.agents.registry_core import AgentCard, AgentToolAccess
from grp_app.providers import OpenRouterClient
from grp_app.tools.grievance import CandidateQuery


class GeographyAgent:
    card = AgentCard.model_validate_json(Path(__file__).with_name("agent_card.json").read_text(encoding="utf-8"))
    input_model = GeographyAgentInput
    output_model = GeographyAgentOutput

    def __init__(self, client: OpenRouterClient, model: str, providers: list[str]) -> None:
        self.client, self.model, self.providers = client, model, providers

    def invoke(self, payload: BaseModel, tools: AgentToolAccess) -> GeographyAgentOutput:
        request = GeographyAgentInput.model_validate(payload)
        query = request.location_query or request.narrative
        candidates = tools.invoke("search_geography", CandidateQuery(candidates=request.candidates, query=query))
        if not candidates.candidates:
            fallback = next((item for item in request.registered_area_ids if any(
                int(candidate.get("area_id", candidate.get("id", -1))) == item
                for candidate in request.candidates)), None)
            if fallback is not None:
                return GeographyAgentOutput(selected_area_id=fallback, source="REGISTERED_ADDRESS_DEFAULT")
            return GeographyAgentOutput(selected_area_id=None, source="UNRESOLVED", uncertainty_codes=["NO_MATCH"])
        class Match(BaseModel):
            selected_area_id: int | None
            confidence: float | None = None
        output = tools.structured_chat(self.client, self.model, [
            {"role": "system", "content": (Path(__file__).parent / "prompts" / "system.md").read_text(encoding="utf-8")},
            {"role": "user", "content": json.dumps({"narrative": request.narrative,
                "location_query": request.location_query, "registered_area_ids": request.registered_area_ids,
                "authoritative_candidates": candidates.candidates}, ensure_ascii=False)},
        ], Match, self.providers)
        valid = {int(item.get("area_id", item.get("id", -1))) for item in candidates.candidates}
        if output.selected_area_id is not None and output.selected_area_id not in valid:
            return GeographyAgentOutput(selected_area_id=None, source="UNRESOLVED", uncertainty_codes=["LOW_CONFIDENCE"])
        if output.selected_area_id is not None:
            return GeographyAgentOutput(selected_area_id=output.selected_area_id, source="AI_EXTRACTED",
                                        confidence=output.confidence)
        fallback = next((item for item in request.registered_area_ids if any(
            int(candidate.get("area_id", candidate.get("id", -1))) == item
            for candidate in request.candidates)), None)
        if fallback is not None:
            return GeographyAgentOutput(selected_area_id=fallback, source="REGISTERED_ADDRESS_DEFAULT",
                                        confidence=output.confidence, uncertainty_codes=["AMBIGUOUS"])
        return GeographyAgentOutput(selected_area_id=None, source="UNRESOLVED", confidence=output.confidence,
                                    uncertainty_codes=["AMBIGUOUS"])
