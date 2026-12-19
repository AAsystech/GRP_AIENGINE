import asyncio
import base64
import hashlib
import json
from dataclasses import replace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from grp_app.providers.openrouter import (
    AsyncOpenRouter,
    PrivacyDenied,
    ProviderFailure,
    ProviderTransient,
)
from scripts.synthetic_fixtures import (
    SYNTHETIC_SYSTEM,
    SYNTHETIC_TEXT,
    SYNTHETIC_TOOLS,
    SyntheticContext,
    SyntheticFixturePolicy,
)


class Output(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str


class Budget:
    def __init__(self):
        self.calls = 0

    async def consume(self):
        self.calls += 1
        if self.calls > 3:
            raise ProviderFailure("budget exhausted")


def fixture():
    policy = SyntheticFixturePolicy(bytes([7]) * 32)
    run_id = uuid4()
    marker = policy.issue_marker(run_id, 1, 2, "water_en")
    context = SyntheticContext(run_id, 1, 2, "water_en", marker, SYNTHETIC_TEXT["water_en"])
    messages = [
        {"role": "system", "content": SYNTHETIC_SYSTEM},
        {"role": "user", "content": context.source_text},
    ]
    return policy, context, messages


def test_synthetic_reasoning_is_scoped_and_privacy_filtered():
    async def exercise():
        seen = []

        def handler(request):
            assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
            body = json.loads(request.content)
            seen.append(body)
            return httpx.Response(
                200,
                json={
                    "model": "openai/gpt-6-luna",
                    "provider": "synthetic-provider",
                    "choices": [{"message": {"content": '{"title":"Water leak"}'}}],
                    "usage": {"prompt_tokens": 4, "completion_tokens": 3, "cost": 0.01},
                },
            )

        policy, context, messages = fixture()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncOpenRouter(
                client, "test-key", "openai/gpt-6-luna", "openai/whisper-large-v3", policy
            )
            budget = Budget()
            result = await provider.reason(context, messages, budget, output_type=Output)
            assert result.output.title == "Water leak" and result.cost == 0.01
            assert budget.calls == 1 and result.input_tokens == 4 and result.output_tokens == 3
            assert seen[0]["provider"] == {
                "only": ["openai"],
                "zdr": True,
                "data_collection": "deny",
                "require_parameters": True,
                "allow_fallbacks": False,
            }
            for bad_context, bad_messages in [
                (replace(context, signature="0" * 64), messages),
                (replace(context, ticket_id=3), messages),
                (replace(context, source_text="Private citizen input"), messages),
                (context, [{"role": "system", "content": "Private system input"}, messages[1]]),
            ]:
                with pytest.raises(PrivacyDenied):
                    await provider.reason(bad_context, bad_messages, budget, output_type=Output)
            with pytest.raises(PrivacyDenied):
                await provider.reason(context, messages, budget, tools=[{"private": "data"}])
            assert len(seen) == 1 and "Private citizen input" not in repr(context)

    asyncio.run(exercise())


def test_unconfigured_reasoning_provider_never_contacts_network():
    async def exercise():
        policy, context, messages = fixture()
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: pytest.fail("network must not be used"))
        ) as client:
            provider = AsyncOpenRouter(client, "", "model", "stt", policy)
            assert not provider.configured
            with pytest.raises(ProviderFailure, match="unavailable"):
                await provider.reason(context, messages, Budget(), output_type=Output)

    asyncio.run(exercise())


def test_reasoning_uses_exactly_one_configured_provider():
    async def exercise():
        policy, context, messages = fixture()

        def handler(request):
            routing = json.loads(request.content)["provider"]
            assert routing["only"] == ["approved-provider"]
            assert routing["allow_fallbacks"] is False
            return httpx.Response(
                200,
                json={"model": "model", "choices": [{"message": {"content": '{"title":"Test"}'}}]},
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncOpenRouter(
                client, "test-key", "model", "stt", policy, reasoning_provider="approved-provider"
            )
            result = await provider.reason(context, messages, Budget(), output_type=Output)
            assert result.output.title == "Test"
            with pytest.raises(ValueError):
                AsyncOpenRouter(client, "key", "model", "stt", policy, reasoning_provider="a,b")

    asyncio.run(exercise())


def test_reasoning_rejects_unexpected_reported_model():
    async def exercise():
        policy, context, messages = fixture()

        def handler(request):
            return httpx.Response(
                200,
                json={
                    "model": "other-model",
                    "choices": [{"message": {"content": '{"title":"Synthetic"}'}}],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncOpenRouter(client, "test-key", "expected-model", "stt", policy)
            with pytest.raises(ProviderFailure, match="unexpected model"):
                await provider.reason(context, messages, Budget(), output_type=Output)

    asyncio.run(exercise())


def test_native_tool_calls_and_malformed_response_are_bounded():
    async def exercise():
        policy, context, messages = fixture()
        bodies = [
            {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "search_locations",
                                        "arguments": '{"query":"Nalluru"}',
                                    },
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {"name": "unapproved_tool", "arguments": "{}"},
                                }
                            ]
                        }
                    }
                ]
            },
            {"choices": [{"message": {"content": "private malformed output"}}]},
        ]
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json=bodies.pop(0))

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
            result = await provider.reason(
                context, messages, Budget(), tools=SYNTHETIC_TOOLS, require_tool=True
            )
            assert result.tool_calls[0].name == "search_locations"
            assert requests[0]["tool_choice"] == "required"
            with pytest.raises(ProviderFailure):
                await provider.reason(context, messages, Budget(), require_tool=True)
            with pytest.raises(ProviderFailure):
                await provider.reason(context, messages, Budget(), tools=SYNTHETIC_TOOLS)
            with pytest.raises(ProviderFailure) as error:
                await provider.reason(context, messages, Budget(), output_type=Output)
            assert "private malformed output" not in str(error.value)

    asyncio.run(exercise())


def test_transient_and_privacy_failures_do_not_leak_provider_bodies():
    async def exercise():
        policy, context, messages = fixture()
        for status, expected in [
            (403, PrivacyDenied),
            (429, ProviderTransient),
            (401, ProviderFailure),
        ]:
            transport = httpx.MockTransport(
                lambda request: httpx.Response(
                    status, headers={"retry-after": "3"}, text="private error"
                )
            )
            async with httpx.AsyncClient(transport=transport) as client:
                budget = Budget()
                provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
                with pytest.raises(expected) as error:
                    await provider.reason(context, messages, budget, output_type=Output)
                assert "private error" not in str(error.value) and budget.calls == 1

    asyncio.run(exercise())


def test_timeouts_and_rate_limits_have_bounded_retries():
    async def exercise():
        policy, context, messages = fixture()
        for failure in ("timeout", "rate"):
            attempts = []

            def handler(request):
                attempts.append(1)
                if failure == "timeout":
                    raise httpx.ReadTimeout("private diagnostic", request=request)
                return httpx.Response(429, headers={"retry-after": "0"}, text="private diagnostic")

            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                budget = Budget()
                provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
                with pytest.raises(ProviderTransient) as error:
                    await provider.reason(context, messages, budget, output_type=Output)
                assert len(attempts) == 3 and budget.calls == 3
                assert "private diagnostic" not in str(error.value)

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "limit_message,expected",
    [
        ("Agent model-call limit exceeded", ProviderTransient),
        ("Run model-call limit exceeded", ProviderFailure),
    ],
)
def test_transient_retry_at_budget_boundary_preserves_the_failure_class(limit_message, expected):
    async def exercise():
        policy, context, messages = fixture()
        calls = []

        class OneCallBudget:
            async def consume(self):
                if calls:
                    raise ProviderFailure(limit_message)

        def handler(request):
            calls.append(request.url.path)
            return httpx.Response(429, headers={"retry-after": "0"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
            with pytest.raises(expected) as error:
                await provider.reason(context, messages, OneCallBudget(), output_type=Output)
            if expected is ProviderFailure:
                assert not isinstance(error.value, ProviderTransient)
            assert len(calls) == 1

    asyncio.run(exercise())


def test_agent_budget_exhausted_before_a_new_request_is_terminal():
    async def exercise():
        policy, context, messages = fixture()

        class ExhaustedBudget:
            async def consume(self):
                raise ProviderFailure("Agent model-call limit exceeded")

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: pytest.fail("no request is allowed"))
        ) as client:
            provider = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
            with pytest.raises(ProviderFailure) as error:
                await provider.reason(context, messages, ExhaustedBudget(), output_type=Output)
            assert not isinstance(error.value, ProviderTransient)

    asyncio.run(exercise())


def test_transcription_requires_authorization_and_preserves_usage():
    async def exercise():
        policy, context, _ = fixture()
        calls = []

        def handler(request):
            calls.append((request, json.loads(request.content)))
            return httpx.Response(
                200,
                json={
                    "text": "Synthetic transcript",
                    "model": "stt",
                    "usage": {
                        "seconds": 2.0,
                        "cost": 0.003,
                        "input_tokens": 12,
                        "output_tokens": 4,
                    },
                },
            )

        class TestOnlyPolicy:
            def assert_audio_allowed(self, context, audio):
                assert audio == b"synthetic-audio"

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            blocked = AsyncOpenRouter(client, "test-key", "model", "stt", policy)
            with pytest.raises(PrivacyDenied):
                await blocked.transcribe(context, b"synthetic-audio", "wav", "en", Budget())
            injected = AsyncOpenRouter(client, "test-key", "model", "stt", TestOnlyPolicy())
            result = await injected.transcribe(context, b"synthetic-audio", "webm", "te", Budget())
            assert (
                result.text == "Synthetic transcript"
                and result.duration_seconds == 2.0
                and result.cost == 0.003
                and result.input_tokens == 12
                and result.output_tokens == 4
            )
            request, payload = calls[0]
            assert request.url.path.endswith("/audio/transcriptions")
            assert request.headers["authorization"] == "Bearer test-key"
            assert payload["language"] == "te"
            assert payload["input_audio"] == {
                "format": "webm",
                "data": base64.b64encode(b"synthetic-audio").decode("ascii"),
            }
            assert payload["model"] == "stt"
            assert "models" not in payload
            assert payload["provider"] == {"zdr": True, "data_collection": "deny"}

    asyncio.run(exercise())


def test_transcription_rejects_empty_provider_output():
    async def exercise():
        _, context, _ = fixture()

        class TestOnlyPolicy:
            def assert_audio_allowed(self, context, audio):
                assert audio == b"synthetic-audio"

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"text": " "}))
        ) as client:
            provider = AsyncOpenRouter(client, "test-key", "model", "stt", TestOnlyPolicy())
            with pytest.raises(ProviderFailure, match="invalid response"):
                await provider.transcribe(context, b"synthetic-audio", "webm", "te", Budget())

    asyncio.run(exercise())


def test_transcription_uses_verified_generation_metadata_and_rejects_mismatch():
    async def exercise():
        policy, context, _ = fixture()
        for model in ("stt", "other-model"):
            calls = []

            def handler(request):
                calls.append(request.url.path)
                if request.method == "POST":
                    return httpx.Response(
                        200,
                        headers={"x-generation-id": "gen-synthetic"},
                        json={"text": "Synthetic transcript"},
                    )
                assert request.url.params["id"] == "gen-synthetic"
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "id": "gen-synthetic",
                            "model": model,
                            "provider_name": "synthetic",
                        }
                    },
                )

            class TestOnlyPolicy:
                def assert_audio_allowed(self, context, audio):
                    assert audio == b"synthetic-audio"

            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                provider = AsyncOpenRouter(client, "test-key", "model", "stt", TestOnlyPolicy())
                if model == "stt":
                    result = await provider.transcribe(
                        context, b"synthetic-audio", "wav", "en", Budget()
                    )
                    assert result.model == "stt" and result.provider == "synthetic"
                else:
                    with pytest.raises(ProviderFailure):
                        await provider.transcribe(
                            context, b"synthetic-audio", "wav", "en", Budget()
                        )
                assert calls == ["/api/v1/audio/transcriptions", "/api/v1/generation"]

    asyncio.run(exercise())


def test_transcription_metadata_failure_does_not_fabricate_model():
    async def exercise():
        _, context, _ = fixture()
        for mode in ("unavailable", "wrong_id", "invalid_header"):
            calls = []

            def handler(request):
                calls.append(request.url.path)
                if request.method == "POST":
                    generation_id = "bad/id" if mode == "invalid_header" else "gen-synthetic"
                    return httpx.Response(
                        200, headers={"x-generation-id": generation_id}, json={"text": "Synthetic"}
                    )
                if mode == "unavailable":
                    return httpx.Response(503, text="private provider detail")
                return httpx.Response(200, json={"data": {"id": "gen-other", "model": "stt"}})

            class TestOnlyPolicy:
                def assert_audio_allowed(self, context, audio):
                    assert audio == b"synthetic-audio"

            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                provider = AsyncOpenRouter(client, "test-key", "model", "stt", TestOnlyPolicy())
                result = await provider.transcribe(
                    context, b"synthetic-audio", "wav", "en", Budget()
                )
                assert result.model is None and result.provider is None
                assert len(calls) == (1 if mode == "invalid_header" else 2)

    asyncio.run(exercise())


def test_transcription_metadata_waits_for_indexing_without_retranscribing():
    async def exercise():
        _, context, _ = fixture()
        requests = []

        def handler(request):
            requests.append(request.method)
            if request.method == "POST":
                return httpx.Response(
                    200,
                    headers={"x-generation-id": "gen-synthetic"},
                    json={"text": "Synthetic"},
                )
            if requests.count("GET") == 1:
                return httpx.Response(404)
            return httpx.Response(200, json={"data": {"id": "gen-synthetic", "model": "stt"}})

        class TestOnlyPolicy:
            def assert_audio_allowed(self, context, audio):
                assert audio == b"synthetic-audio"

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncOpenRouter(client, "test-key", "model", "stt", TestOnlyPolicy())
            with patch(
                "grp_app.providers.openrouter.asyncio.sleep", new_callable=AsyncMock
            ) as sleep:
                result = await provider.transcribe(
                    context, b"synthetic-audio", "wav", "en", Budget()
                )
            assert result.model == "stt"
            assert requests == ["POST", "GET", "GET"]
            sleep.assert_awaited_once_with(5)

    asyncio.run(exercise())


def test_audio_authorization_is_bound_to_fixture_digest_and_run(monkeypatch):
    policy, context, _ = fixture()
    audio = b"fixed synthetic fixture"
    monkeypatch.setattr(
        "scripts.synthetic_fixtures.SYNTHETIC_WATER_AUDIO_SHA256",
        hashlib.sha256(audio).hexdigest(),
    )
    policy.assert_audio_allowed(context, audio)
    with pytest.raises(PrivacyDenied):
        policy.assert_audio_allowed(context, audio + b"altered")
    with pytest.raises(PrivacyDenied):
        policy.assert_audio_allowed(replace(context, run_id=uuid4()), audio)


@pytest.mark.parametrize(
    "fixture_id,digest_name",
    [
        ("water_guntur_webm_en", "SYNTHETIC_GUNTUR_WEBM_SHA256"),
        ("water_guntur_pronunciation_en", "SYNTHETIC_GUNTUR_PRONUNCIATION_SHA256"),
        ("road_te", "SYNTHETIC_TELUGU_ROAD_AUDIO_SHA256"),
        ("road_te_slow", "SYNTHETIC_TELUGU_ROAD_SLOW_AUDIO_SHA256"),
        ("road_te_neural", "SYNTHETIC_TELUGU_ROAD_NEURAL_AUDIO_SHA256"),
        ("road_te_short_alt", "SYNTHETIC_TELUGU_ROAD_ALT_AUDIO_SHA256"),
        ("road_te_no_location", "SYNTHETIC_TELUGU_ROAD_NO_LOCATION_SHA256"),
    ],
)
def test_audio_fixture_requires_its_own_exact_digest_and_signature(
    monkeypatch, fixture_id, digest_name
):
    policy = SyntheticFixturePolicy(bytes([7]) * 32)
    run_id = uuid4()
    marker = policy.issue_marker(run_id, 1, 2, fixture_id)
    context = SyntheticContext(run_id, 1, 2, fixture_id, marker, SYNTHETIC_TEXT[fixture_id])
    audio = b"synthetic webm"
    monkeypatch.setattr(
        "scripts.synthetic_fixtures." + digest_name,
        hashlib.sha256(audio).hexdigest(),
    )
    policy.assert_audio_allowed(context, audio)
    transcript = "Synthetic transcript"
    signature = policy._transcript_signature(context, audio, transcript)
    policy.verify_transcript(
        replace(context, transcript=transcript, transcript_signature=signature)
    )
    with pytest.raises(PrivacyDenied):
        policy.assert_audio_allowed(context, audio + b"changed")
    with pytest.raises(PrivacyDenied):
        policy.verify_transcript(
            replace(context, transcript=transcript + " changed", transcript_signature=signature)
        )
