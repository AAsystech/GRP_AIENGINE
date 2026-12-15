from langgraph.graph import END, START, StateGraph

from grp_app.ai.nodes.speech import make_speech_node
from grp_app.ai.states import SpeechState
from grp_app.providers import OpenRouterClient


def build_speech_graph(client: OpenRouterClient, model: str, voice: str, allowed_providers: list[str]):
    graph = StateGraph(SpeechState)
    graph.add_node("synthesize", make_speech_node(client, model, voice, allowed_providers))
    graph.add_edge(START, "synthesize")
    graph.add_edge("synthesize", END)
    return graph.compile()
