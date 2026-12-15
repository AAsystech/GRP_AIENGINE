from __future__ import annotations

from grp_app.ai.schemas import SpeechResult
from grp_app.ai.states import SpeechState
from grp_app.providers import OpenRouterClient


def make_speech_node(client: OpenRouterClient, model: str, voice: str, allowed_providers: list[str]):
    def synthesize(state: SpeechState) -> SpeechState:
        audio, content_type = client.synthesize_speech(model, state.get("text", ""), voice, allowed_providers)
        return {"result": SpeechResult(audio=audio, content_type=content_type)}
    return synthesize
