from langgraph.graph import END, START, StateGraph

from grp_app.ai.nodes.routing import (
    make_case_recommendation_node, mark_human_review_required,
    mark_recommendation_ready, recommendation_outcome,
)
from grp_app.ai.states import ProcessingState
from grp_app.providers import OpenRouterClient


def build_case_processing_graph(client: OpenRouterClient, model: str, allowed_providers: list[str],
                                system_prompt: str | None = None):
    graph = StateGraph(ProcessingState)
    graph.add_node("recommend", make_case_recommendation_node(client, model, allowed_providers, system_prompt))
    graph.add_node("review_required", mark_human_review_required)
    graph.add_node("ready", mark_recommendation_ready)
    graph.add_edge(START, "recommend")
    graph.add_conditional_edges("recommend", recommendation_outcome,
                                {"review": "review_required", "ready": "ready"})
    graph.add_edge("review_required", END)
    graph.add_edge("ready", END)
    return graph.compile()
