from __future__ import annotations

from typing import Callable, Literal

from langgraph.graph import END, START, StateGraph

from grp_app.ai.nodes.intake import (
    intake_outcome, mark_clarification_required, mark_ready_for_review,
    make_interpret_transcript_node, make_reference_loader_node,
    make_transcribe_node, make_understanding_node,
)
from grp_app.ai.states import IntakeState
from grp_app.providers import OpenRouterClient


def build_understanding_graph(client: OpenRouterClient, model: str, allowed_providers: list[str],
                              system_prompt: str | None = None):
    graph = StateGraph(IntakeState)
    graph.add_node("understand", make_understanding_node(client, model, allowed_providers, system_prompt))
    graph.add_node("clarification", mark_clarification_required)
    graph.add_node("ready", mark_ready_for_review)
    graph.add_edge(START, "understand")
    graph.add_conditional_edges("understand", intake_outcome,
                                {"clarification": "clarification", "ready": "ready"})
    graph.add_edge("clarification", END)
    graph.add_edge("ready", END)
    return graph.compile()


def build_voice_intake_graph(client: OpenRouterClient, transcription_model: str, understanding_model: str,
                             allowed_providers: list[str],
                             reference_loader: Callable[[str, Literal["en", "te"]], tuple[list[dict[str, object]], list[dict[str, object]]]] | None = None):
    graph = StateGraph(IntakeState)
    graph.add_node("transcribe", make_transcribe_node(client, transcription_model, allowed_providers))
    graph.add_node("load_references", make_reference_loader_node(reference_loader))
    graph.add_node("interpret", make_interpret_transcript_node(client, understanding_model, allowed_providers))
    graph.add_node("clarification", mark_clarification_required)
    graph.add_node("ready", mark_ready_for_review)
    graph.add_edge(START, "transcribe")
    graph.add_edge("transcribe", "load_references")
    graph.add_edge("load_references", "interpret")
    graph.add_conditional_edges("interpret", intake_outcome,
                                {"clarification": "clarification", "ready": "ready"})
    graph.add_edge("clarification", END)
    graph.add_edge("ready", END)
    return graph.compile()
