"""Opt-in, bounded live OpenRouter check using a fixed fictional fixture."""

import asyncio
import argparse
import base64
import hashlib
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field

from grp_app.config import AppConfig
from grp_app.providers.openrouter import (
    AsyncOpenRouter,
    PrivacyDenied,
    ProviderFailure,
    ProviderTransient,
)
from scripts.synthetic_fixtures import (
    SYNTHETIC_SYSTEM,
    SYNTHETIC_GUNTUR_AUDIO_SHA256,
    SYNTHETIC_GUNTUR_WEBM_SHA256,
    SYNTHETIC_TELUGU_ROAD_AUDIO_SHA256,
    SYNTHETIC_TELUGU_ROAD_SLOW_AUDIO_SHA256,
    SYNTHETIC_TELUGU_ROAD_NEURAL_AUDIO_SHA256,
    SYNTHETIC_TELUGU_ROAD_ALT_AUDIO_SHA256,
    SYNTHETIC_TELUGU_ROAD_NO_LOCATION_SHA256,
    SYNTHETIC_TELUGU_ROAD_GENERIC_SHA256,
    SYNTHETIC_TEXT,
    SYNTHETIC_TOOLS,
    SyntheticContext,
    SyntheticFixturePolicy,
)


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=120)


class TeluguResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Literal["road_damage", "water_leak", "other"] = Field(
        description="The subject of the fictional grievance."
    )


class Budget:
    def __init__(self):
        self.remaining = 1

    async def consume(self):
        if not self.remaining:
            raise ProviderTransient("Synthetic test budget exhausted")
        self.remaining -= 1


async def main(tool_call: bool, audio_path: Path | None, telugu: bool, no_language_hint: bool):
    transcription_status = []
    try:
        config = AppConfig()
        if not config.openrouter_api_key.get_secret_value().strip():
            print("OpenRouter synthetic test: credential unavailable")
            return 1
        policy = SyntheticFixturePolicy(
            base64.b64decode(config.identity_binding_hmac_key.get_secret_value(), altchars=b"-_")
        )
        run_id = uuid4()
        audio = None
        audio_format = "wav"
        fixture = "road_te" if telugu else "water_en"
        if audio_path is not None:
            if audio_path.stat().st_size > 10_000_000:
                print("OpenRouter synthetic test: invalid fixture")
                return 1
            audio = audio_path.read_bytes()
            if hashlib.sha256(audio).hexdigest() == SYNTHETIC_GUNTUR_AUDIO_SHA256:
                fixture = "water_guntur_en"
            elif hashlib.sha256(audio).hexdigest() == SYNTHETIC_GUNTUR_WEBM_SHA256:
                fixture = "water_guntur_webm_en"
                audio_format = "webm"
            elif hashlib.sha256(audio).hexdigest() == SYNTHETIC_TELUGU_ROAD_AUDIO_SHA256:
                fixture = "road_te"
            elif hashlib.sha256(audio).hexdigest() == SYNTHETIC_TELUGU_ROAD_SLOW_AUDIO_SHA256:
                fixture = "road_te_slow"
            elif hashlib.sha256(audio).hexdigest() == SYNTHETIC_TELUGU_ROAD_NEURAL_AUDIO_SHA256:
                fixture = "road_te_neural"
            elif hashlib.sha256(audio).hexdigest() == SYNTHETIC_TELUGU_ROAD_ALT_AUDIO_SHA256:
                fixture = "road_te_short_alt"
            elif hashlib.sha256(audio).hexdigest() == SYNTHETIC_TELUGU_ROAD_NO_LOCATION_SHA256:
                fixture = "road_te_no_location"
            elif hashlib.sha256(audio).hexdigest() == SYNTHETIC_TELUGU_ROAD_GENERIC_SHA256:
                fixture = "road_te_generic"
        marker = policy.issue_marker(run_id, 1, 1, fixture)
        context = SyntheticContext(run_id, 1, 1, fixture, marker, SYNTHETIC_TEXT[fixture])
        messages = [
            {"role": "system", "content": SYNTHETIC_SYSTEM},
            {"role": "user", "content": context.source_text},
        ]
        generation_ids = []

        async def capture_generation(response):
            if response.request.url.path.endswith("/audio/transcriptions"):
                generation_ids.append(response.headers.get("x-generation-id"))
                transcription_status.append(response.status_code)

        async with httpx.AsyncClient(
            follow_redirects=False, event_hooks={"response": [capture_generation]}
        ) as client:
            provider = AsyncOpenRouter(
                client,
                config.openrouter_api_key.get_secret_value(),
                config.openrouter_reasoning_model,
                config.openrouter_stt_model,
                policy,
                reasoning_provider=config.openrouter_reasoning_provider,
            )
            if audio_path is not None:
                result = await provider.transcribe(
                    context,
                    audio,
                    audio_format,
                    None if no_language_hint else "te" if fixture.startswith("road_te") else "en",
                    Budget(),
                )
                words = result.text.casefold()
                expected = (
                    any(term in words for term in ("road", "pothole", "రోడ", "రహదారి", "గుంత"))
                    if fixture.startswith("road_te")
                    else "water" in words and "pipe" in words
                )
                if not expected:
                    print("OpenRouter synthetic test: transcript did not preserve expected terms")
                    return 1
                print("OpenRouter synthetic test: pinned fictional audio transcribed")
                reported_model = result.model
                metadata_status = None
                if reported_model is None and generation_ids and generation_ids[-1]:
                    for attempt in range(7):
                        response = await client.get(
                            "https://openrouter.ai/api/v1/generation",
                            params={"id": generation_ids[-1]},
                            headers={
                                "Authorization": "Bearer "
                                + config.openrouter_api_key.get_secret_value()
                            },
                            timeout=15,
                        )
                        metadata_status = response.status_code
                        if response.status_code == 200:
                            data = response.json().get("data")
                            if isinstance(data, dict):
                                reported_model = data.get("model")
                            break
                        if response.status_code != 404:
                            break
                        if attempt < 6:
                            await asyncio.sleep(5)
                if reported_model != config.openrouter_stt_model:
                    print(
                        "OpenRouter synthetic test: generation header "
                        + ("present" if generation_ids and generation_ids[-1] else "absent")
                        + f"; metadata HTTP {metadata_status if metadata_status is not None else 'not queried'}"
                        + ("; model supplied" if reported_model else "; model not supplied")
                    )
                    print(
                        "OpenRouter synthetic test: actual transcription model identity unavailable or mismatched"
                    )
                    return 1
                print("OpenRouter synthetic test: configured transcription model identity verified")
                return 0
            result = await provider.reason(
                context,
                messages,
                Budget(),
                output_type=None if tool_call else TeluguResult if telugu else Result,
                tools=SYNTHETIC_TOOLS if tool_call else None,
                require_tool=tool_call,
            )
        if (tool_call and not result.tool_calls) or (not tool_call and result.output is None):
            print("OpenRouter synthetic test: expected result unavailable")
            return 1
        if result.model != config.openrouter_reasoning_model:
            print("OpenRouter synthetic test: returned model identity did not match")
            return 1
        if telugu and result.output.topic != "road_damage":
            print("OpenRouter synthetic test: Telugu grievance topic was not identified")
            return 1
        print(
            "OpenRouter synthetic test: native tool call succeeded"
            if tool_call
            else "OpenRouter synthetic test: structured reasoning succeeded"
        )
        print("OpenRouter synthetic test: configured model identity verified")
        return 0
    except PrivacyDenied:
        print("OpenRouter synthetic test: provider access or privacy routing unavailable")
    except ProviderTransient:
        print("OpenRouter synthetic test: provider temporarily unavailable")
    except ProviderFailure as exc:
        category = (
            "unexpected model"
            if str(exc) == "AI provider returned an unexpected model"
            else "invalid response"
            if str(exc) == "AI provider returned an invalid response"
            else "request failed"
        )
        print(
            "OpenRouter synthetic test: provider "
            + category
            + f"; transcription HTTP {transcription_status[-1] if transcription_status else 'not available'}"
        )
    except Exception:
        print("OpenRouter synthetic test: configuration or connection unavailable")
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tool-call", action="store_true")
    mode.add_argument("--audio", type=Path)
    mode.add_argument("--telugu", action="store_true")
    parser.add_argument("--no-language-hint", action="store_true")
    args = parser.parse_args()
    raise SystemExit(
        asyncio.run(main(args.tool_call, args.audio, args.telugu, args.no_language_hint))
    )
