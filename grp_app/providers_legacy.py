"""Provider adapters only; these do not implement authentication or expose routes."""

from __future__ import annotations

import json
import re
import socket
import ssl
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from pydantic import BaseModel, ValidationError


class ProviderError(Exception):
    """Sanitized error without a provider response, credential or payload."""

    def __init__(
        self,
        message: str,
        *,
        category: str = "provider_error",
        http_status: int | None = None,
        business_status: str = "unknown",
        markers: tuple[str, ...] = (),
    ):
        super().__init__(message)
        self.category, self.http_status, self.business_status = (
            category,
            http_status,
            business_status,
        )
        self.markers = markers


SAFE_PROVIDER_MARKERS = frozenset(
    {
        "account",
        "active",
        "allow",
        "allowed",
        "api",
        "authentication",
        "balance",
        "blocked",
        "captcha",
        "channel",
        "configuration",
        "disabled",
        "enable",
        "enabled",
        "error",
        "expired",
        "found",
        "identifier",
        "inactive",
        "incorrect",
        "invalid",
        "missing",
        "mobile",
        "not",
        "number",
        "permission",
        "plan",
        "recipient",
        "required",
        "sms",
        "subscription",
        "template",
        "user",
        "valid",
        "verification",
        "widget",
    }
)


def provider_error_markers(body: Any) -> tuple[str, ...]:
    """Return fixed safe words only; never include raw provider text or values."""
    message = body.get("message") if isinstance(body, dict) else None
    if not isinstance(message, str):
        return ()
    message = re.sub(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+", " ", message)
    return tuple(sorted(set(re.findall(r"[a-z]+", message.casefold())) & SAFE_PROVIDER_MARKERS))


def provider_error_category(body: Any) -> str:
    """Map untrusted provider text to a small, fixed set of non-sensitive categories."""
    message = body.get("message") if isinstance(body, dict) else None
    text = message.casefold() if isinstance(message, str) else ""
    if "widget" in text and "captcha" not in text and "auth" not in text:
        if "not" in text and "allowed" in text:
            return "widget_request_not_allowed"
        if any(term in text for term in ("not found", "not exist", "does not exist", "no such")):
            return "widget_not_found"
        if any(term in text for term in ("disabled", "inactive", "not active", "not enabled")):
            return "widget_disabled"
        if "id" in text and any(term in text for term in ("invalid", "incorrect", "wrong")):
            return "widget_id_invalid"
    for terms, category in (
        (
            ("authkey", "auth key", "authentication", "auth value", "permission", "unauthorized"),
            "authentication",
        ),
        (("captcha",), "captcha_configuration"),
        (("widget not found", "widget is not found", "widget does not exist"), "widget_not_found"),
        (("invalid widget", "invalid widgetid", "invalid widget id"), "widget_id_invalid"),
        (
            ("widget is disabled", "widget disabled", "widget is inactive", "widget inactive"),
            "widget_disabled",
        ),
        (("widget",), "widget_configuration"),
        (("balance", "credit", "quota"), "account_limit"),
        (("rate limit", "too many"), "rate_limit"),
        (("template",), "template_configuration"),
        (("mobile", "phone", "email", "identifier"), "identifier"),
        (("expired",), "expired"),
        (("otp",), "otp_rejected"),
    ):
        if any(term in text for term in terms):
            return category
    return "provider_rejected"


class TransportResponse(dict):
    def __init__(self, value: dict[str, Any], status: int):
        super().__init__(value)
        self.http_status = status


Transport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]
BinaryTransport = Callable[
    [str, dict[str, str], dict[str, Any], float], tuple[bytes, str, int | None]
]


def json_transport(
    url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
) -> dict[str, Any]:
    request = Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, hdrs, newurl):
            return None

    try:
        with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            data = response.read(1_000_001)
            status = response.status
        if len(data) > 1_000_000:
            raise ValueError("response too large")
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError("invalid response")
        return TransportResponse(result, status)
    except HTTPError as exc:
        try:
            body = json.loads(exc.read(1_000_001))
        except (ValueError, OSError):
            body = None
        category = provider_error_category(body) if isinstance(body, dict) else "http_error"
        marker = body.get("type") if isinstance(body, dict) else None
        business_status = (
            {"error": "rejected", "success": "accepted"}.get(marker, "unknown")
            if isinstance(marker, str)
            else "unknown"
        )
        raise ProviderError(
            "Provider request failed",
            category=category,
            http_status=exc.code,
            business_status=business_status,
            markers=provider_error_markers(body),
        ) from None
    except URLError as exc:
        reason = exc.reason
        category = (
            "tls"
            if isinstance(reason, ssl.SSLError)
            else "dns"
            if isinstance(reason, socket.gaierror)
            else "timeout"
            if isinstance(reason, (TimeoutError, socket.timeout))
            else "network"
        )
        raise ProviderError("Provider request failed", category=category) from None
    except ssl.SSLError:
        raise ProviderError("Provider request failed", category="tls") from None
    except TimeoutError:
        raise ProviderError("Provider request failed", category="timeout") from None
    except OSError:
        raise ProviderError("Provider request failed", category="network") from None
    except ValueError:
        raise ProviderError(
            "Provider returned an invalid response", category="invalid_response"
        ) from None


def binary_json_transport(
    url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
) -> tuple[bytes, str, int | None]:
    """Send JSON and receive bounded audio bytes without retaining/logging them."""
    request = Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, hdrs, newurl):
            return None

    try:
        with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            data = response.read(20_000_001)
            status = response.status
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if len(data) > 20_000_000:
            raise ProviderError(
                "Provider response exceeded the audio limit",
                category="response_too_large",
                http_status=status,
            )
        if not content_type.startswith("audio/"):
            raise ProviderError(
                "Provider returned an invalid audio response",
                category="invalid_response",
                http_status=status,
            )
        return data, content_type, status
    except HTTPError as exc:
        try:
            body = json.loads(exc.read(1_000_001))
        except (ValueError, OSError):
            body = None
        category = provider_error_category(body) if isinstance(body, dict) else "http_error"
        raise ProviderError(
            "Provider request failed",
            category=category,
            http_status=exc.code,
            business_status="rejected" if isinstance(body, dict) else "unknown",
            markers=provider_error_markers(body),
        ) from None
    except URLError as exc:
        reason = exc.reason
        category = (
            "tls"
            if isinstance(reason, ssl.SSLError)
            else "dns"
            if isinstance(reason, socket.gaierror)
            else "timeout"
            if isinstance(reason, (TimeoutError, socket.timeout))
            else "network"
        )
        raise ProviderError("Provider request failed", category=category) from None
    except ssl.SSLError:
        raise ProviderError("Provider request failed", category="tls") from None
    except TimeoutError:
        raise ProviderError("Provider request failed", category="timeout") from None
    except OSError:
        raise ProviderError("Provider request failed", category="network") from None


class MSG91Client:
    BASE = "https://api.msg91.com/api/v5/widget/"
    ACCESS_TOKEN_VERIFY_URL = "https://control.msg91.com/api/v5/widget/verifyAccessToken"

    def __init__(
        self,
        auth_key: str,
        widget_id: str,
        timeout: float = 20,
        transport: Transport = json_transport,
    ):
        if not auth_key.strip() or not widget_id.strip() or not 0 < timeout <= 120:
            raise ValueError("MSG91 configuration is incomplete")
        self._key, self._widget, self._timeout, self._transport = (
            auth_key,
            widget_id,
            timeout,
            transport,
        )
        self.last_http_status: int | None = None

    def _post(self, url: str, payload: dict[str, Any]) -> str:
        body = self._transport(
            url, {"authkey": self._key, "content-type": "application/json"}, payload, self._timeout
        )
        self.last_http_status = getattr(body, "http_status", None)
        message = body.get("message")
        if body.get("type") != "success" or not isinstance(message, str) or not message.strip():
            is_error = body.get("type") == "error"
            raise ProviderError(
                "MSG91 rejected the request or returned an invalid response",
                category=provider_error_category(body) if is_error else "invalid_response",
                http_status=self.last_http_status,
                business_status="rejected" if is_error else "unknown",
                markers=provider_error_markers(body),
            )
        return message

    def _call(self, operation: str, payload: dict[str, Any]) -> str:
        return self._post(self.BASE + operation, payload)

    def send(self, identifier: str) -> str:
        return self._call("sendOtp", {"widgetId": self._widget, "identifier": identifier})

    def retry(self, request_id: str, retry_channel: str | None = None) -> str:
        payload = {"widgetId": self._widget, "reqId": request_id}
        if retry_channel is not None:
            payload["retryChannel"] = retry_channel
        return self._call("retryOtp", payload)

    def verify(self, request_id: str, otp: str) -> str:
        return self._call("verifyOtp", {"widgetId": self._widget, "reqId": request_id, "otp": otp})

    def verify_access_token(self, token: str, expected_identifier: str) -> None:
        # MSG91 widget returns international phone numbers without the leading +.
        # Normalize only this documented representation; reject every other mismatch.
        identifier = self._post(self.ACCESS_TOKEN_VERIFY_URL, {"access-token": token})
        if expected_identifier.startswith("+") and identifier.isascii() and identifier.isdigit():
            identifier = "+" + identifier
        if identifier != expected_identifier:
            raise ProviderError("MSG91 verified identifier does not match the challenge")


class OpenRouterClient:
    BASE = "https://openrouter.ai/api/v1/"

    def __init__(
        self,
        api_key: str,
        timeout: float = 20,
        transport: Transport = json_transport,
        binary_transport: BinaryTransport = binary_json_transport,
    ):
        if not api_key.strip() or not 0 < timeout <= 120:
            raise ValueError("OpenRouter configuration is incomplete")
        self._key, self._timeout, self._transport = api_key, timeout, transport
        self._binary_transport = binary_transport
        self.last_http_status: int | None = None

    @staticmethod
    def _safe_routing(providers: list[str]) -> dict[str, Any]:
        routing: dict[str, Any] = {
            "allow_fallbacks": False,
            "zdr": True,
            "data_collection": "deny",
            "require_parameters": True,
        }
        if providers:
            routing["only"] = providers
        return routing

    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        response_schema: dict[str, Any],
        providers: list[str],
    ) -> dict[str, Any]:
        if not model.strip() or not messages or not response_schema:
            raise ValueError("Model, messages and response schema are required")
        routing = self._safe_routing(providers)
        payload = {
            "model": model,
            "messages": messages,
            "response_format": {"type": "json_schema", "json_schema": response_schema},
            "provider": routing,
        }
        body = self._transport(
            self.BASE + "chat/completions",
            {"Authorization": "Bearer " + self._key, "Content-Type": "application/json"},
            payload,
            self._timeout,
        )
        self.last_http_status = getattr(body, "http_status", None)
        try:
            result = json.loads(body["choices"][0]["message"]["content"])
            if not isinstance(result, dict):
                raise ValueError
            return result
        except (KeyError, TypeError, IndexError, ValueError):
            raise ProviderError("OpenRouter returned invalid structured output") from None

    def structured_chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        output_type: type[BaseModel],
        providers: list[str],
    ) -> BaseModel:
        response_schema = {
            "name": output_type.__name__,
            "strict": True,
            "schema": output_type.model_json_schema(),
        }
        result = self.chat(model, messages, response_schema, providers)
        try:
            return output_type.model_validate(result, strict=True)
        except ValidationError:
            raise ProviderError("OpenRouter output failed local schema validation") from None

    def transcribe(
        self,
        model: str,
        audio: bytes,
        audio_format: str,
        language: str | None,
        providers: list[str],
    ) -> str:
        """Transcribe a bounded recording through OpenRouter's dedicated STT API."""
        if not model.strip() or not audio or len(audio) > 15_000_000:
            raise ValueError("A recording between 1 byte and 15 MB is required")
        normalized_format = audio_format.casefold().lstrip(".").strip()
        if normalized_format not in {"wav", "mp3", "flac", "m4a", "webm"}:
            raise ValueError("Unsupported recording format")
        payload: dict[str, Any] = {
            "model": model,
            "input_audio": {
                "data": __import__("base64").b64encode(audio).decode("ascii"),
                "format": normalized_format,
            },
            "provider": self._safe_routing(providers),
        }
        if language in {"en", "te"}:
            payload["language"] = language
        body = self._transport(
            self.BASE + "audio/transcriptions",
            {"Authorization": "Bearer " + self._key, "Content-Type": "application/json"},
            payload,
            self._timeout,
        )
        self.last_http_status = getattr(body, "http_status", None)
        transcript = body.get("text")
        if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 20_000:
            raise ProviderError(
                "OpenRouter returned invalid transcription output",
                category="invalid_response",
                http_status=self.last_http_status,
            )
        return transcript.strip()

    def synthesize_speech(
        self, model: str, text: str, voice: str, providers: list[str]
    ) -> tuple[bytes, str]:
        """Return bounded MP3 bytes; callers must avoid logging or persisting them."""
        if not model.strip() or not voice.strip() or not 1 <= len(text.strip()) <= 5_000:
            raise ValueError("Model, voice and bounded speech text are required")
        payload = {
            "model": model,
            "input": text.strip(),
            "voice": voice,
            "response_format": "mp3",
            "provider": self._safe_routing(providers),
        }
        data, content_type, status = self._binary_transport(
            self.BASE + "audio/speech",
            {"Authorization": "Bearer " + self._key, "Content-Type": "application/json"},
            payload,
            self._timeout,
        )
        self.last_http_status = status
        if not data or content_type not in {"audio/mpeg", "audio/mp3"}:
            raise ProviderError(
                "OpenRouter returned invalid speech output",
                category="invalid_response",
                http_status=status,
            )
        return data, content_type
