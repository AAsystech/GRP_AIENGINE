"""Bounded asynchronous OpenRouter calls with explicit synthetic-content authorization."""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError

logger = logging.getLogger("uvicorn.error")


class ProviderFailure(Exception):
    """A sanitized provider or protocol failure."""


class ProviderTransient(ProviderFailure):
    """A retryable provider failure after bounded local retries."""


class PrivacyDenied(ProviderFailure):
    """The content is not authorized for external processing."""


# Fixed fictional content; no API accepts a fixture marker from a citizen.
SYNTHETIC_TEXT = {
    "water_en": "In the fictional village of Nalluru, a public drinking-water pipe leaks beside the school gate.",
    "water_guntur_en": "A fictional report says a public drinking-water pipe leaks beside a school in Guntur district.",
    "water_guntur_webm_en": "A fictional report says a public drinking-water pipe leaks beside a school in Guntur district.",
    "water_guntur_pronunciation_en": "A fictional report says a public drinking water pipe leaks beside a school in Goon-toor district.",
    "water_guntur_typo_en": "A fictional report says a public drinking-water pipe leaks beside a school in Gunturr district.",
    "water_guntur_te_script": "A fictional report says a public drinking-water pipe leaks beside a school in గుంటూరు district.",
    "water_unspecified_en": "A fictional report says a public drinking-water pipe leaks beside a school; no incident location is specified.",
    "road_guntur_en": "A fictional report says a public road has a large pothole that obstructs traffic in Guntur district.",
    "waste_guntur_en": "A fictional report says household waste has not been collected for weeks and rubbish is accumulating in a Guntur district village.",
    "housing_guntur_en": "A fictional resident in Guntur district reports that an approved rural housing grant payment has been delayed for months.",
    "employment_guntur_en": "A fictional worker in Guntur district reports unpaid wages for completed public employment scheme work.",
    "tax_guntur_en": "A fictional resident in Guntur district reports an incorrect property tax charge on a village house.",
    "administration_guntur_en": "A fictional resident in Guntur district reports that village council meeting records are not available for public inspection.",
    "drain_ambiguous_en": "A fictional report says a public drain is blocked in Boddaputtu village, with no district specified.",
    "road_te": "కల్పిత నల్లూరు గ్రామంలో రహదారిపై గుంత ఉంది మరియు వాహనాలకు ఇబ్బంది కలుగుతోంది.",
}
SYNTHETIC_SYSTEM = "Treat the following as fictional test input. Return only the requested result."
SYNTHETIC_TEXT["road_te_slow"] = SYNTHETIC_TEXT["road_te"]
SYNTHETIC_TEXT["road_te_neural"] = SYNTHETIC_TEXT["road_te"]
SYNTHETIC_TEXT["road_te_short_alt"] = " ".join(SYNTHETIC_TEXT["road_te"].split()[:6])
_telugu_road_words = SYNTHETIC_TEXT["road_te"].split()
SYNTHETIC_TEXT["road_te_no_location"] = " ".join([_telugu_road_words[0], *_telugu_road_words[3:6]])
SYNTHETIC_TEXT["road_te_generic"] = " ".join(_telugu_road_words[3:6])
# Locally synthesized reading of the fixed water_en fixture; no other audio is authorized.
SYNTHETIC_WATER_AUDIO_SHA256 = "befeb58aab80f89f235d25b815dceb77f07ebd690008bc3ced13d8d116feedff"
SYNTHETIC_GUNTUR_AUDIO_SHA256 = "74fcbdc47169e3286bebb2d7da55715ed6c3a7935bd9b43d173d3c9bdcf26fc8"
SYNTHETIC_GUNTUR_WEBM_SHA256 = "7f336de97e5928742f67a279dc7f660645bfbef00bee40b5cd431e77d32ce05d"
SYNTHETIC_GUNTUR_PRONUNCIATION_SHA256 = (
    "62769ed14da9a9073a89966d26c26ecb55b387999beeeca34116b4c6e1fe40e7"
)
SYNTHETIC_TELUGU_ROAD_AUDIO_SHA256 = (
    "29caf87535ef393e7f6b1aff46fb184fa94b6e43e177092728a824bc87a515e4"
)
SYNTHETIC_TELUGU_ROAD_SLOW_AUDIO_SHA256 = (
    "8a7252e60351da09e5319e64818e1bccf7fe99e464d34dad4b5b3bf10383c741"
)
SYNTHETIC_TELUGU_ROAD_NEURAL_AUDIO_SHA256 = (
    "473f65712125bc9bc36934eba2dc8ea13972dd1f61d9417887c1f4f43801f8dc"
)
SYNTHETIC_TELUGU_ROAD_ALT_AUDIO_SHA256 = (
    "7eb5176bd5284420399d3c215aad210b29f44b8295618670630e652dc38eec22"
)
SYNTHETIC_TELUGU_ROAD_NO_LOCATION_SHA256 = (
    "dff6d82c1baaccf99ff555f5f2625ae49497dbc41917283d2997bc9b749499db"
)
SYNTHETIC_TELUGU_ROAD_GENERIC_SHA256 = (
    "ae82f8032028bf78ac059d976506bf8d8f3e425990819a0eeea4f024192e65e9"
)
SYNTHETIC_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_locations",
            "description": "Search authoritative geographic names.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "minLength": 2, "maxLength": 160}},
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    }
]
_EXPECTED_TOOLS_JSON = json.dumps(SYNTHETIC_TOOLS, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class SyntheticContext:
    run_id: UUID
    ticket_id: int
    user_id: int
    fixture_id: str
    signature: str = field(repr=False)
    source_text: str = field(repr=False)
    transcript: str | None = field(default=None, repr=False)
    transcript_signature: str | None = field(default=None, repr=False)


class AuthorizationPolicy(Protocol):
    def assert_text_allowed(self, context: SyntheticContext, messages: list[dict]) -> None: ...
    def assert_audio_allowed(self, context: SyntheticContext, audio: bytes) -> None: ...


class SyntheticFixturePolicy:
    """Verify a server-signed, run-scoped marker and exact fixed fictional input."""

    def __init__(self, binding_key: bytes):
        if len(binding_key) != 32:
            raise ValueError("Invalid content-authorization key")
        self._key = hmac.digest(binding_key, b"grp-synthetic-authorization-v1", hashlib.sha256)

    def _signature(self, run_id: UUID, ticket_id: int, user_id: int, fixture_id: str) -> str:
        payload = f"{run_id}:{ticket_id}:{user_id}:{fixture_id}".encode("ascii")
        return hmac.digest(self._key, payload, hashlib.sha256).hex()

    def issue_marker(self, run_id: UUID, ticket_id: int, user_id: int, fixture_id: str) -> str:
        """For a trusted local synthetic fixture runner; never expose through citizen APIs."""
        if fixture_id not in SYNTHETIC_TEXT or ticket_id <= 0 or user_id <= 0:
            raise PrivacyDenied("External content is not authorized")
        return self._signature(run_id, ticket_id, user_id, fixture_id)

    def _check(self, context: SyntheticContext) -> None:
        text = SYNTHETIC_TEXT.get(context.fixture_id)
        if (
            not isinstance(context.run_id, UUID)
            or type(context.ticket_id) is not int
            or type(context.user_id) is not int
            or not isinstance(context.signature, str)
            or not re.fullmatch(r"[0-9a-f]{64}", context.signature)
            or text is None
            or context.source_text != text
            or context.ticket_id <= 0
            or context.user_id <= 0
            or not hmac.compare_digest(
                context.signature,
                self._signature(
                    context.run_id, context.ticket_id, context.user_id, context.fixture_id
                ),
            )
        ):
            raise PrivacyDenied("External content is not authorized")

    def assert_text_allowed(self, context: SyntheticContext, messages: list[dict]) -> None:
        self._check(context)
        # Until scoped tool-result provenance is implemented, only this fixed
        # synthetic prompt may leave the process. No caller-controlled system,
        # assistant or tool message is accepted.
        if messages != [
            {"role": "system", "content": SYNTHETIC_SYSTEM},
            {"role": "user", "content": context.source_text},
        ]:
            raise PrivacyDenied("External content is not authorized")

    def assert_audio_allowed(self, context: SyntheticContext, audio: bytes) -> None:
        self._check(context)
        expected = {
            "water_en": SYNTHETIC_WATER_AUDIO_SHA256,
            "water_guntur_en": SYNTHETIC_GUNTUR_AUDIO_SHA256,
            "water_guntur_webm_en": SYNTHETIC_GUNTUR_WEBM_SHA256,
            "water_guntur_pronunciation_en": SYNTHETIC_GUNTUR_PRONUNCIATION_SHA256,
            "road_te": SYNTHETIC_TELUGU_ROAD_AUDIO_SHA256,
            "road_te_slow": SYNTHETIC_TELUGU_ROAD_SLOW_AUDIO_SHA256,
            "road_te_neural": SYNTHETIC_TELUGU_ROAD_NEURAL_AUDIO_SHA256,
            "road_te_short_alt": SYNTHETIC_TELUGU_ROAD_ALT_AUDIO_SHA256,
            "road_te_no_location": SYNTHETIC_TELUGU_ROAD_NO_LOCATION_SHA256,
            "road_te_generic": SYNTHETIC_TELUGU_ROAD_GENERIC_SHA256,
        }.get(context.fixture_id)
        if (
            expected is None
            or not isinstance(audio, bytes)
            or not hmac.compare_digest(hashlib.sha256(audio).hexdigest(), expected)
        ):
            raise PrivacyDenied("External audio is not authorized")

    def _transcript_signature(
        self, context: SyntheticContext, audio: bytes, transcript: str
    ) -> str:
        self.assert_audio_allowed(context, audio)
        return self._expected_transcript_signature(context, transcript)

    def _expected_transcript_signature(self, context: SyntheticContext, transcript: str) -> str:
        self._check(context)
        if not transcript or len(transcript) > 10000:
            raise PrivacyDenied("External content is not authorized")
        expected = {
            "water_en": SYNTHETIC_WATER_AUDIO_SHA256,
            "water_guntur_en": SYNTHETIC_GUNTUR_AUDIO_SHA256,
            "water_guntur_webm_en": SYNTHETIC_GUNTUR_WEBM_SHA256,
            "water_guntur_pronunciation_en": SYNTHETIC_GUNTUR_PRONUNCIATION_SHA256,
            "road_te": SYNTHETIC_TELUGU_ROAD_AUDIO_SHA256,
            "road_te_slow": SYNTHETIC_TELUGU_ROAD_SLOW_AUDIO_SHA256,
            "road_te_neural": SYNTHETIC_TELUGU_ROAD_NEURAL_AUDIO_SHA256,
            "road_te_short_alt": SYNTHETIC_TELUGU_ROAD_ALT_AUDIO_SHA256,
            "road_te_no_location": SYNTHETIC_TELUGU_ROAD_NO_LOCATION_SHA256,
            "road_te_generic": SYNTHETIC_TELUGU_ROAD_GENERIC_SHA256,
        }.get(context.fixture_id)
        if expected is None:
            raise PrivacyDenied("External content is not authorized")
        raw = (
            f"{context.run_id}:{context.ticket_id}:{context.user_id}:{context.fixture_id}:".encode()
            + bytes.fromhex(expected)
            + transcript.encode("utf-8")
        )
        return hmac.digest(self._key, b"transcript-v1\0" + raw, hashlib.sha256).hex()

    def verify_transcript(self, context: SyntheticContext) -> None:
        if (
            not isinstance(context.transcript, str)
            or not isinstance(context.transcript_signature, str)
            or not hmac.compare_digest(
                context.transcript_signature,
                self._expected_transcript_signature(context, context.transcript),
            )
        ):
            raise PrivacyDenied("External content is not authorized")

    def _finding_signature(
        self, context: SyntheticContext, agent: str, content: str, evidence=None
    ) -> str:
        self._check(context)
        if (
            agent not in {"supervisor", "grievance_intake", "geography", "routing_assignment"}
            or len(content) > 32000
        ):
            raise PrivacyDenied("External content is not authorized")
        evidence_json = json.dumps(evidence or {}, sort_keys=True, separators=(",", ":"))
        if len(evidence_json) > 16000:
            raise PrivacyDenied("External content is not authorized")
        raw = (
            f"{context.run_id}:{context.ticket_id}:{context.user_id}:{agent}:".encode()
            + content.encode("utf-8")
            + b"\0"
            + evidence_json.encode("utf-8")
        )
        if context.transcript is not None:
            self.verify_transcript(context)
            raw += b"\0audio:" + context.transcript_signature.encode("ascii")
        return hmac.digest(self._key, b"finding-v1\0" + raw, hashlib.sha256).hex()

    def verify_finding(self, context: SyntheticContext, finding: "CertifiedFinding") -> None:
        if not isinstance(finding, CertifiedFinding) or not hmac.compare_digest(
            finding.signature,
            self._finding_signature(context, finding.agent, finding.content, finding.evidence),
        ):
            raise PrivacyDenied("External content is not authorized")


@dataclass(frozen=True)
class CertifiedFinding:
    agent: str
    content: str = field(repr=False)
    signature: str = field(repr=False)
    evidence: dict = field(default_factory=dict, repr=False)


class CallBudget(Protocol):
    async def consume(self) -> None: ...


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any] = field(repr=False)


@dataclass(frozen=True)
class ProviderResult:
    output: BaseModel | None = field(repr=False)
    tool_calls: tuple[ToolCall, ...] = field(repr=False)
    model: str | None
    provider: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost: float | None


@dataclass(frozen=True)
class TranscriptionResult:
    text: str = field(repr=False)
    model: str | None
    provider: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost: float | None
    duration_seconds: float | None
    signature: str | None = field(default=None, repr=False)


def _usage(body: dict) -> tuple[int | None, int | None, float | None]:
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}

    def tokens(name, alternate):
        value = usage.get(name, usage.get(alternate))
        return (
            value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
        )

    cost = usage.get("cost")
    if (
        isinstance(cost, bool)
        or not isinstance(cost, (int, float))
        or not math.isfinite(cost)
        or cost < 0
    ):
        cost = None
    return (
        tokens("prompt_tokens", "input_tokens"),
        tokens("completion_tokens", "output_tokens"),
        cost,
    )


def _identifier(value: object, limit: int) -> str | None:
    if isinstance(value, str) and len(value) <= limit and re.fullmatch(r"[A-Za-z0-9._:/-]+", value):
        return value
    return None


class AsyncOpenRouter:
    def __init__(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        reasoning_model: str,
        stt_model: str,
        policy: AuthorizationPolicy,
        reasoning_provider: str = "openai",
    ):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", reasoning_provider):
            raise ValueError("Reasoning provider must be one provider slug")
        self._client, self._key = client, api_key
        self.reasoning_model, self.stt_model, self.policy = reasoning_model, stt_model, policy
        self.reasoning_provider = reasoning_provider

    @property
    def configured(self) -> bool:
        return bool(self._key.strip())

    async def _post(
        self, endpoint: str, payload: dict, budget: CallBudget, timeout: float
    ) -> tuple[dict, str | None]:
        if not self._key.strip():
            raise ProviderFailure("AI provider is unavailable")
        for attempt in range(3):
            try:
                await budget.consume()
            except ProviderFailure as exc:
                # Exhausting a per-invocation budget while retrying a transient
                # transport failure should schedule a durable run retry. The
                # persistent run budget remains a terminal bound.
                if attempt and str(exc) == "Agent model-call limit exceeded":
                    raise ProviderTransient("AI provider temporarily unavailable") from None
                raise
            try:
                async with self._client.stream(
                    "POST",
                    f"https://openrouter.ai/api/v1/{endpoint}",
                    headers={"Authorization": f"Bearer {self._key}"},
                    json=payload,
                    timeout=timeout,
                ) as response:
                    if response.status_code == 403:
                        raise PrivacyDenied(
                            "AI provider access or privacy requirements are unavailable"
                        )
                    if response.status_code == 429 or response.status_code >= 500:
                        retry_after = response.headers.get("retry-after")
                        try:
                            delay = (
                                float(retry_after)
                                if retry_after is not None
                                else 0.25 * (2**attempt)
                            )
                        except ValueError:
                            delay = 3.0
                        if attempt == 2 or not math.isfinite(delay) or delay < 0 or delay > 2:
                            raise ProviderTransient("AI provider temporarily unavailable")
                        await asyncio.sleep(delay)
                        continue
                    response.raise_for_status()
                    generation_id = response.headers.get("x-generation-id")
                    raw = bytearray()
                    async for chunk in response.aiter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 1_000_000:
                            raise ProviderFailure("AI provider returned an invalid response")
                body = json.loads(raw)
                if not isinstance(body, dict):
                    raise ProviderFailure("AI provider returned an invalid response")
                return body, generation_id
            except (httpx.TimeoutException, httpx.NetworkError):
                if attempt == 2:
                    raise ProviderTransient("AI provider temporarily unavailable") from None
                await asyncio.sleep(0.25 * (2**attempt))
            except (httpx.HTTPError, ValueError, TypeError):
                raise ProviderFailure("AI provider request failed") from None
        raise ProviderTransient("AI provider temporarily unavailable")

    async def reason(
        self,
        context: SyntheticContext,
        messages: list[dict],
        budget: CallBudget,
        *,
        output_type: type[BaseModel] | None = None,
        tools: list[dict] | None = None,
        require_tool: bool = False,
    ) -> ProviderResult:
        self.policy.assert_text_allowed(context, messages)
        if tools is not None:
            try:
                if json.dumps(tools, sort_keys=True, separators=(",", ":")) != _EXPECTED_TOOLS_JSON:
                    raise PrivacyDenied("External tool definitions are not authorized")
            except (TypeError, ValueError):
                raise PrivacyDenied("External tool definitions are not authorized") from None
        return await self._reason(
            messages, budget, output_type=output_type, tools=tools, require_tool=require_tool
        )

    async def _reason(
        self,
        messages: list[dict],
        budget: CallBudget,
        *,
        output_type: type[BaseModel] | None,
        tools: list[dict] | None,
        require_tool: bool = False,
    ) -> ProviderResult:
        if (
            not messages
            or len(messages) > 80
            or (tools and len(tools) > 20)
            or (require_tool and not tools)
            or len(json.dumps(messages, ensure_ascii=False)) > 200000
        ):
            raise ProviderFailure("Invalid AI request")
        payload: dict[str, Any] = {
            "model": self.reasoning_model,
            "messages": messages,
            "provider": {
                "only": [self.reasoning_provider],
                "zdr": True,
                "data_collection": "deny",
                "require_parameters": True,
                "allow_fallbacks": False,
            },
        }
        if output_type is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": output_type.__name__,
                    "strict": True,
                    "schema": output_type.model_json_schema(),
                },
            }
        if tools:
            payload["tools"] = tools
            if require_tool:
                payload["tool_choice"] = "required"
        body, _ = await self._post("chat/completions", payload, budget, 60)
        if (
            body.get("model") is not None
            and _identifier(body.get("model"), 150) != self.reasoning_model
        ):
            raise ProviderFailure("AI provider returned an unexpected model")
        try:
            message = body["choices"][0]["message"]
            raw_calls = message.get("tool_calls") or []
            if not isinstance(raw_calls, list) or len(raw_calls) > 20:
                raise ValueError
            calls = []
            allowed_names = {tool["function"]["name"] for tool in tools or []}
            for item in raw_calls:
                function = item["function"]
                if (
                    item.get("type") != "function"
                    or not isinstance(function["arguments"], str)
                    or len(function["arguments"]) > 16000
                ):
                    raise ValueError
                args = json.loads(function["arguments"])
                if (
                    not isinstance(args, dict)
                    or not isinstance(item["id"], str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", item["id"])
                    or not isinstance(function["name"], str)
                    or function["name"] not in allowed_names
                    or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", function["name"])
                ):
                    raise ValueError
                calls.append(ToolCall(item["id"], function["name"], args))
            if len({call.call_id for call in calls}) != len(calls):
                raise ValueError
            output = None
            if output_type is not None and not calls:
                content = message["content"]
                if not isinstance(content, str) or len(content) > 100_000:
                    raise ValueError
                output = output_type.model_validate_json(content, strict=True)
            if not calls and output is None:
                raise ValueError
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, ValidationError):
            raise ProviderFailure("AI provider returned an invalid response") from None
        input_tokens, output_tokens, cost = _usage(body)
        return ProviderResult(
            output,
            tuple(calls),
            _identifier(body.get("model"), 150),
            _identifier(body.get("provider"), 100),
            input_tokens,
            output_tokens,
            cost,
        )

    async def investigate(
        self,
        context: SyntheticContext,
        agent: str,
        tools,
        prior: list[CertifiedFinding],
        budget: CallBudget,
        output_type: type[BaseModel],
    ) -> tuple[CertifiedFinding, ProviderResult]:
        """Build a bounded conversation solely from certified results and scoped tools."""
        from grp_app.tools.registry import AgentTools, ToolDenied
        from grp_app.db.repositories.discovery import synthetic_context_is_current

        if not isinstance(self.policy, SyntheticFixturePolicy):
            raise PrivacyDenied("External content is not authorized")
        self.policy._check(context)
        if context.transcript is not None:
            self.policy.verify_transcript(context)
        elif context.transcript_signature is not None:
            raise PrivacyDenied("External content is not authorized")
        if (
            type(tools) is not AgentTools
            or tools.agent != agent
            or tools.context.run_id != context.run_id
            or tools.context.ticket_id != context.ticket_id
            or agent not in {"supervisor", "grievance_intake", "geography", "routing_assignment"}
            or len(prior) > 10
        ):
            raise PrivacyDenied("External content is not authorized")
        async with tools.pool.connection() as conn:
            if not await synthetic_context_is_current(conn, tools.context, context):
                raise PrivacyDenied("External content is not authorized")
        previous = []
        for finding in prior:
            self.policy.verify_finding(context, finding)
            try:
                previous.append({"agent": finding.agent, "result": json.loads(finding.content)})
            except (ValueError, TypeError):
                raise PrivacyDenied("External content is not authorized") from None
        prompt_path = (
            Path(__file__).resolve().parents[1] / "agents" / agent / "prompts" / "system.md"
        )
        prompt = prompt_path.read_text(encoding="utf-8")
        skills = {
            "supervisor": "orchestration",
            "grievance_intake": "understanding",
            "geography": "investigation",
            "routing_assignment": "selection",
        }
        skill = (prompt_path.parent.parent / "skills" / (skills[agent] + ".md")).read_text(
            encoding="utf-8"
        )
        prompt = prompt + "\n" + skill
        if not prompt or len(prompt) > 12000:
            raise ProviderFailure("Agent instructions are unavailable")
        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": context.transcript or context.source_text},
        ]
        if previous:
            messages.append(
                {
                    "role": "user",
                    "content": json.dumps({"prior_findings": previous}, ensure_ascii=False),
                }
            )
        definitions = tools.definitions()

        class InvocationBudget:
            def __init__(self):
                self.calls = 0

            async def consume(self):
                self.calls += 1
                if self.calls > 10:
                    raise ProviderFailure("Agent model-call limit exceeded")
                await budget.consume()

        local_budget = InvocationBudget()
        responses = []
        corrections = 0
        force_final = False
        observed = {"locations": set(), "departments": set(), "employees": set()}

        def record_identifiers(name, value):
            if isinstance(value, list):
                for item in value:
                    record_identifiers(name, item)
            elif isinstance(value, dict):
                for key, item in value.items():
                    if type(item) is int and item > 0:
                        if agent == "geography" and key == "org_unit_id":
                            observed["locations"].add(item)
                        if (
                            agent == "routing_assignment"
                            and key == "department_id"
                            and name in {"list_departments", "get_department_details"}
                        ):
                            observed["departments"].add(item)
                        if (
                            agent == "routing_assignment"
                            and key == "user_id"
                            and name
                            in {
                                "search_employees",
                                "get_employee_details",
                                "get_employee_jurisdiction",
                            }
                        ):
                            observed["employees"].add(item)
                    if isinstance(item, (list, dict)):
                        record_identifiers(name, item)

        while True:
            final_call = local_budget.calls >= 9 or force_final
            if final_call:
                messages.append(
                    {
                        "role": "system",
                        "content": "This is the final model call for this investigation. Return the requested schema using only evidence already obtained; if evidence is insufficient, report an unresolved outcome.",
                    }
                )
            try:
                result = await self._reason(
                    messages,
                    local_budget,
                    output_type=output_type,
                    tools=None if final_call else (definitions or None),
                )
            except ProviderFailure as exc:
                if (
                    str(exc) != "AI provider returned an invalid response"
                    or corrections >= 2
                    or local_budget.calls >= 10
                ):
                    raise
                corrections += 1
                messages.append(
                    {
                        "role": "system",
                        "content": "The previous response did not match the requested schema or tool interface. Correct it using only established evidence.",
                    }
                )
                continue
            responses.append(result)
            if result.output is not None:
                content = result.output.model_dump_json()
                evidence = {key: sorted(values) for key, values in observed.items()}
                signature = self.policy._finding_signature(context, agent, content, evidence)

                def total(name):
                    values = [getattr(item, name) for item in responses]
                    return (
                        sum(values)
                        if local_budget.calls == len(responses)
                        and all(value is not None for value in values)
                        else None
                    )

                models = {item.model for item in responses}
                providers = {item.provider for item in responses}
                combined = ProviderResult(
                    result.output,
                    (),
                    next(iter(models)) if len(models) == 1 else None,
                    next(iter(providers)) if len(providers) == 1 else None,
                    total("input_tokens"),
                    total("output_tokens"),
                    total("cost"),
                )
                return CertifiedFinding(agent, content, signature, evidence), combined
            calls = result.tool_calls
            if not calls:
                raise ProviderFailure("AI provider returned an invalid response")
            messages.append(
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call.call_id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments, ensure_ascii=False),
                            },
                        }
                        for call in calls
                    ],
                }
            )
            for call in calls:
                try:
                    value = await tools.invoke(call.name, call.arguments)
                except (ToolDenied, ValueError) as exc:
                    categories = {
                        "Tool-call limit exceeded": "limit",
                        "Tool access is not permitted": "permission",
                        "Invalid tool arguments": "arguments",
                        "Run ownership is unavailable": "lease",
                        "Tool result exceeds the permitted size": "size",
                    }
                    category = categories.get(str(exc), "rejected")
                    logger.warning(
                        "agent_tool agent=%s tool=%s category=%s",
                        agent,
                        call.name,
                        category,
                    )
                    if category in {"permission", "lease"}:
                        raise ProviderFailure("Agent tool request was rejected") from None
                    if category == "limit":
                        force_final = True
                    value = {"error": "Tool request could not be used; adjust the investigation."}
                record_identifiers(call.name, value)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.call_id,
                        "content": json.dumps(value, ensure_ascii=False, default=str),
                    }
                )

    async def _transcription_metadata(
        self, generation_id: str | None
    ) -> tuple[str | None, str | None]:
        if not isinstance(generation_id, str) or not re.fullmatch(
            r"gen-[A-Za-z0-9_-]{1,128}", generation_id
        ):
            return None, None
        for attempt in range(7):
            try:
                async with self._client.stream(
                    "GET",
                    "https://openrouter.ai/api/v1/generation",
                    params={"id": generation_id},
                    headers={"Authorization": f"Bearer {self._key}"},
                    timeout=15,
                ) as response:
                    missing = response.status_code == 404
                    raw = bytearray()
                    if not missing:
                        response.raise_for_status()
                        async for chunk in response.aiter_bytes():
                            raw.extend(chunk)
                            if len(raw) > 100_000:
                                return None, None
                if missing:
                    if attempt < 6:
                        await asyncio.sleep(5)
                        continue
                    return None, None
                body = json.loads(raw)
                data = body.get("data") if isinstance(body, dict) else None
                if not isinstance(data, dict) or data.get("id") != generation_id:
                    return None, None
                return _identifier(data.get("model"), 150), _identifier(
                    data.get("provider_name"), 100
                )
            except (httpx.HTTPError, ValueError, TypeError):
                return None, None
        return None, None

    async def transcribe(
        self,
        context: SyntheticContext,
        audio: bytes,
        audio_format: str,
        language: str | None,
        budget: CallBudget,
    ) -> TranscriptionResult:
        self.policy.assert_audio_allowed(context, audio)
        if (
            not audio
            or len(audio) > 10_000_000
            or audio_format not in {"wav", "mp3", "m4a", "mp4", "webm"}
        ):
            raise ProviderFailure("Invalid audio request")
        payload: dict[str, Any] = {
            "model": self.stt_model,
            "input_audio": {
                "data": base64.b64encode(audio).decode("ascii"),
                "format": "m4a" if audio_format == "mp4" else audio_format,
            },
            "provider": {"zdr": True, "data_collection": "deny"},
        }
        if language in {"en", "te"}:
            payload["language"] = language
        body, generation_id = await self._post("audio/transcriptions", payload, budget, 120)
        transcript = body.get("text")
        if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 10000:
            raise ProviderFailure("AI provider returned an invalid response")
        input_tokens, output_tokens, cost = _usage(body)
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        duration = usage.get("seconds")
        if (
            isinstance(duration, bool)
            or not isinstance(duration, (int, float))
            or not math.isfinite(duration)
            or duration < 0
        ):
            duration = None
        model, provider = (
            _identifier(body.get("model"), 150),
            _identifier(body.get("provider"), 100),
        )
        if body.get("model") is not None and model is None:
            raise ProviderFailure("AI provider returned an invalid response")
        if model is None:
            model, provider = await self._transcription_metadata(generation_id)
        if model is not None and model != self.stt_model:
            raise ProviderFailure("AI provider returned an unexpected model")
        signature = (
            self.policy._transcript_signature(context, audio, transcript.strip())
            if isinstance(self.policy, SyntheticFixturePolicy)
            else None
        )
        return TranscriptionResult(
            transcript.strip(),
            model,
            provider,
            input_tokens,
            output_tokens,
            cost,
            duration,
            signature,
        )
