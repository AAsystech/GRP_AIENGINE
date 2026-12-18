"""Asynchronous MSG91 widget protocol, with sanitized failures."""

import json
import re

import httpx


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


def provider_error_markers(body: object) -> tuple[str, ...]:
    """Extract only fixed diagnostic words, never provider-supplied values."""
    message = body.get("message") if isinstance(body, dict) else None
    if not isinstance(message, str):
        return ()
    message = re.sub(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+", " ", message)
    return tuple(sorted(set(re.findall(r"[a-z]+", message.casefold())) & SAFE_PROVIDER_MARKERS))


def provider_error_category(body: object) -> str:
    """Map untrusted provider text to fixed, non-sensitive diagnostic categories."""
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


class Msg91Error(Exception):
    """MSG91 could not complete a request."""


class Msg91HttpError(Msg91Error):
    """A sanitized HTTP failure; response content is not retained."""

    def __init__(self, status: int):
        super().__init__("Identity provider unavailable")
        self.http_status = status
        self.category = (
            "authentication"
            if status in {401, 403}
            else "rate_limit"
            if status == 429
            else "unavailable"
        )


class Msg91Rejected(Msg91Error):
    """The provider explicitly rejected a request."""

    def __init__(self, body: object):
        super().__init__("Identity provider rejected request")
        self.category = provider_error_category(body)
        self.markers = provider_error_markers(body)


class Msg91Uncertain(Msg91Error):
    """Verification may have consumed the OTP without establishing identity."""


class AsyncMsg91:
    def __init__(self, client: httpx.AsyncClient, auth_key: str, widget_id: str):
        self._client = client
        self._auth_key = auth_key
        self._widget_id = widget_id

    @property
    def configured(self) -> bool:
        return bool(self._auth_key.strip() and self._widget_id.strip())

    async def _post(self, operation: str, payload: dict) -> str:
        if not self._auth_key.strip() or not self._widget_id.strip():
            raise Msg91Error("Identity provider unavailable")
        try:
            async with self._client.stream(
                "POST",
                f"https://api.msg91.com/api/v5/widget/{operation}",
                headers={"authkey": self._auth_key},
                json=payload,
            ) as response:
                response.raise_for_status()
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > 16_384:
                        raise Msg91Error("Identity provider returned an invalid response")
            body = json.loads(raw)
            message = body.get("message") if isinstance(body, dict) else None
            if isinstance(body, dict) and body.get("type") == "error":
                raise Msg91Rejected(body)
            if (
                not isinstance(body, dict)
                or body.get("type") != "success"
                or not isinstance(message, str)
                or not message.strip()
            ):
                raise Msg91Error("Identity provider returned an invalid response")
            return message
        except httpx.HTTPStatusError as exc:
            raise Msg91HttpError(exc.response.status_code) from None
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            raise Msg91Error("Identity provider unavailable") from None

    async def send(self, normalized_contact: str) -> str:
        identifier = (
            normalized_contact[1:] if normalized_contact.startswith("+") else normalized_contact
        )
        return await self._post("sendOtp", {"widgetId": self._widget_id, "identifier": identifier})

    async def retry(self, provider_reference: str, retry_channel: str | None = None) -> str:
        payload = {"widgetId": self._widget_id, "reqId": provider_reference}
        if retry_channel is not None:
            payload["retryChannel"] = retry_channel
        return await self._post("retryOtp", payload)

    async def verify(self, provider_reference: str, otp: str, expected_contact: str) -> None:
        try:
            token = await self._post(
                "verifyOtp", {"widgetId": self._widget_id, "reqId": provider_reference, "otp": otp}
            )
        except Msg91Rejected:
            raise
        except Msg91Error:
            raise Msg91Uncertain("Identity provider verification is uncertain") from None
        try:
            verified = await self._post("verifyAccessToken", {"access-token": token})
        except Msg91Error:
            raise Msg91Uncertain("Identity provider verification is uncertain") from None
        if expected_contact.startswith("+") and verified.isascii() and verified.isdigit():
            verified = "+" + verified
        elif not expected_contact.startswith("+"):
            verified = verified.casefold()
        if verified != expected_contact:
            raise Msg91Uncertain("Identity provider verification is uncertain")
