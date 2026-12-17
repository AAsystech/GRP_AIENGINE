from __future__ import annotations

from pathlib import Path
from pydantic import BaseModel

from grp_app.agents.contracts import IntakeAgentInput, IntakeAgentOutput
from grp_app.agents.registry_core import AgentCard, AgentToolAccess
from grp_app.ai.graphs.intake import build_understanding_graph
from grp_app.providers import OpenRouterClient
from grp_app.tools.grievance import GrievanceCandidates


class GrievanceIntakeAgent:
    card = AgentCard.model_validate_json(Path(__file__).with_name("agent_card.json").read_text(encoding="utf-8"))
    input_model = IntakeAgentInput
    output_model = IntakeAgentOutput

    def __init__(self, client: OpenRouterClient, model: str, providers: list[str]) -> None:
        self.client, self.model, self.providers = client, model, providers

    def invoke(self, payload: BaseModel, tools: AgentToolAccess) -> IntakeAgentOutput:
        request = IntakeAgentInput.model_validate(payload)
        categories = tools.invoke("get_issue_categories", GrievanceCandidates(candidates=request.categories))
        system_prompt = (Path(__file__).parent / "prompts" / "system.md").read_text(encoding="utf-8")
        graph = build_understanding_graph(tools.bounded_client(self.client), self.model, self.providers, system_prompt)
        result = graph.invoke({"text": request.narrative, "language_hint": request.language,
            "categories": categories.candidates, "locations": request.location_candidates,
            "clarification_history": []})["result"]
        # The legacy result contract retains a nullable field for compatibility;
        # the citizen workflow never presents or waits for a clarification.
        result.clarification_question = None
        return IntakeAgentOutput(understanding=result)
