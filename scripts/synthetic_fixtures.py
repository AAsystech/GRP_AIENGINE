"""Fictional inputs and fixture-only policy for local verification utilities."""

import hashlib
import hmac
import json
import re
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from grp_app.providers.openrouter import CertifiedFinding, EvidencePolicy, PrivacyDenied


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


class SyntheticFixturePolicy(EvidencePolicy):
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
