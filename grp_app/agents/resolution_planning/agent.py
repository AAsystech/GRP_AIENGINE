from __future__ import annotations

import json
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field

from grp_app.agents.contracts import ResolutionPlan, ResolutionPlanningInput
from grp_app.agents.registry_core import AgentCard, AgentToolAccess
from grp_app.providers_legacy import OpenRouterClient
from grp_app.tools.grievance import CandidateQuery


class _ResolutionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposed_actions: list[dict[str, object]] = Field(default_factory=list, max_length=8)
    uncertainty_codes: list[str] = Field(default_factory=list, max_length=2)


class ResolutionPlanningAgent:
    card = AgentCard.model_validate_json(
        Path(__file__).with_name("agent_card.json").read_text(encoding="utf-8")
    )
    input_model = ResolutionPlanningInput
    output_model = ResolutionPlan

    def __init__(self, client: OpenRouterClient, model: str, providers: list[str]) -> None:
        self.client, self.model, self.providers = client, model, providers

    def invoke(self, payload: BaseModel, tools: AgentToolAccess) -> ResolutionPlan:
        request = ResolutionPlanningInput.model_validate(payload)
        policies = tools.invoke(
            "get_approved_policies", CandidateQuery(candidates=request.policy_context)
        )
        result = tools.structured_chat(
            self.client,
            self.model,
            [
                {
                    "role": "system",
                    "content": (Path(__file__).parent / "prompts" / "system.md").read_text(
                        encoding="utf-8"
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "title": request.title,
                            "summary": request.summary,
                            "language": request.language,
                            "department_candidates": request.department_candidates,
                            "approved_policy_context": policies.candidates,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            _ResolutionOutput,
            self.providers,
        )
        return ResolutionPlan.model_validate(result.model_dump())
