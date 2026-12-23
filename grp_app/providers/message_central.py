"""Message Central VerifyNow OTP provider with bounded, sanitized responses."""

import base64
import json
import logging
import re

import httpx

from grp_app.providers.otp import OTPHttpError, OTPProvider, OTPProviderError, OTPRejected, OTPUncertain
from grp_app.identity_contracts import normalize_email, normalize_mobile

_BASE_URL = "https://cpaas.messagecentral.com/verification/v3"
_MAX_RESPONSE_BYTES = 16_384
_MOBILE = re.compile(r"^\+(91|1)([0-9]{10})$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_EXPLICIT_OTP_FAILURES = {702, 705}


class SensitiveHttpLogFilter(logging.Filter):
    """Redact sensitive HTTP request details when installed on application handlers."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        message = re.sub(r"\?[^\s\"'<>]*", "?<redacted>", message)
        message = re.sub(
            r"(?i)(authToken['\"]?\s*:\s*(?:b)?['\"])[^'\"]*(['\"])",
            r"\1<redacted>\2",
            message,
        )
        message = re.sub(
            r"(?i)(authToken\s*[=:]\s*)(?:b)?(['\"])(.*?)\2",
            r"\1\2<redacted>\2",
            message,
        )
        message = re.sub(
            r"(?i)(authToken\s*[=:]\s*)[^\s,\"'}>]+", r"\1<redacted>", message
        )
        message = re.sub(
            r"(?i)((?:x-)?(?:otp|code|contact|email|mobileNumber|verificationId|phone)\s*[=:]\s*)(?:b)?(['\"]?)[^\s,;}'\"]+",
            r"\1\2<redacted>",
            message,
        )
        message = re.sub(
            r"(?i)(['\"](?:x-)?(?:contact|email|mobileNumber|verificationId|otp|code)['\"]\s*:\s*(?:b)?['\"])[^'\"]*(['\"])",
            r"\1<redacted>\2",
            message,
        )
        record.msg = message
        record.args = ()
        return True


def configure_sensitive_http_logging() -> None:
    """Redact application handlers and suppress HTTP transport debug output."""
    sensitive_filter = SensitiveHttpLogFilter()
    root = logging.getLogger()
    loggers = [candidate for candidate in logging.Logger.manager.loggerDict.values() if isinstance(candidate, logging.Logger)]
    handlers = {*root.handlers, logging.lastResort}
    for candidate in loggers:
        handlers.update(candidate.handlers)
    for handler in handlers:
        if not any(isinstance(item, SensitiveHttpLogFilter) for item in handler.filters):
            handler.addFilter(sensitive_filter)
    for candidate in loggers:
        if not (
            candidate.name == "httpx"
            or candidate.name.startswith("httpx.")
            or candidate.name == "httpcore"
            or candidate.name.startswith("httpcore.")
        ):
            continue
        candidate.setLevel(logging.WARNING)
        if not any(isinstance(item, SensitiveHttpLogFilter) for item in candidate.filters):
            candidate.addFilter(sensitive_filter)


class AsyncMessageCentral(OTPProvider):
    """Async adapter for Message Central's VerifyNow SMS and email APIs."""

    provider_id = "message_central"

    def __init__(self, client: httpx.AsyncClient, auth_token: str, otp_length: int = 6):
        self._client = client
        self._auth_token = auth_token
        if not 4 <= otp_length <= 8:
            raise ValueError("OTP length must be between 4 and 8")
        self._otp_length = otp_length

    @property
    def configured(self) -> bool:
        return bool(self._auth_token.strip())

    async def _request(self, method: str, operation: str, **kwargs) -> dict:
        if not self.configured:
            raise OTPProviderError("Identity provider unavailable")
        try:
            async with self._client.stream(
                method,
                f"{_BASE_URL}/{operation}",
                headers={"authToken": self._auth_token},
                follow_redirects=False,
                **kwargs,
            ) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > _MAX_RESPONSE_BYTES:
                        raise ValueError("response too large")
            parsed = json.loads(body)
        except httpx.HTTPStatusError as exc:
            raise OTPHttpError(exc.response.status_code) from None
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            raise OTPProviderError("Identity provider unavailable") from None
        if not isinstance(parsed, dict):
            raise OTPProviderError("Identity provider returned an invalid response")
        return parsed

    @staticmethod
    def _code(value: object) -> str | None:
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            return None
        return str(value)

    @classmethod
    def _business_code(cls, body: dict) -> str | None:
        outer = cls._code(body.get("responseCode"))
        data = body.get("data")
        nested = cls._code(data.get("responseCode")) if isinstance(data, dict) else None
        return outer if outer != "200" else (nested or outer)

    @staticmethod
    def _message_success(body: dict) -> bool:
        return body.get("message") == "SUCCESS"

    @staticmethod
    def _reference(verification_id: str, contact: str) -> str:
        payload = json.dumps(
            {"contact": contact, "verification_id": verification_id},
            separators=(",", ":"),
        ).encode("utf-8")
        return "mc1." + base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")

    @staticmethod
    def _decode_reference(provider_reference: str) -> tuple[str, str]:
        try:
            if not provider_reference.startswith("mc1."):
                raise ValueError
            encoded = provider_reference[4:]
            payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
            verification_id = payload["verification_id"]
            contact = payload["contact"]
            if (
                not isinstance(verification_id, str)
                or not verification_id
                or not isinstance(contact, str)
                or not contact
            ):
                raise ValueError
            return verification_id, contact
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            raise OTPUncertain("Identity provider verification is uncertain") from None

    @staticmethod
    def _normalize_returned_mobile(value: object, country_code: str) -> str | None:
        if not isinstance(value, str):
            return None
        compact = re.sub(r"[ ()-]", "", value.strip())
        if re.fullmatch(r"\+(?:91|1)[0-9]{10}", compact):
            try:
                return normalize_mobile(compact)
            except ValueError:
                return None
        if not compact.isascii() or not compact.isdigit():
            return None
        if len(compact) == 10:
            national_number = compact
        elif compact.startswith(country_code) and len(compact) == len(country_code) + 10:
            national_number = compact[len(country_code) :]
        else:
            return None
        try:
            return normalize_mobile(f"+{country_code}{national_number}")
        except ValueError:
            return None

    @classmethod
    def _returned_contact_matches(cls, data: dict, expected_contact: str) -> bool:
        try:
            expected_mobile = normalize_mobile(expected_contact)
        except ValueError:
            expected_mobile = None
        if expected_mobile is not None:
            country_code = "91" if expected_mobile.startswith("+91") else "1"
            returned_country = data.get("countryCode")
            if returned_country is not None and str(returned_country) != country_code:
                return False
            returned_mobile = data.get("mobileNumber")
            if returned_mobile is None:
                return True
            return cls._normalize_returned_mobile(returned_mobile, country_code) == expected_mobile

        try:
            normalized_expected_email = normalize_email(expected_contact)
        except ValueError:
            return False
        returned_email = data.get("email") or data.get("emailAddress")
        if returned_email is None:
            return True
        try:
            return normalize_email(returned_email) == normalized_expected_email
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _canonical_contact(contact: str) -> str:
        try:
            return normalize_mobile(contact)
        except ValueError:
            try:
                return normalize_email(contact)
            except ValueError:
                raise OTPRejected("identifier") from None

    async def send(self, normalized_contact: str) -> str:
        params = {"otpLength": self._otp_length}
        normalized_contact = self._canonical_contact(normalized_contact)
        mobile = _MOBILE.fullmatch(normalized_contact)
        if mobile:
            country_code, national_number = mobile.groups()
            params.update(
                {"flowType": "SMS", "countryCode": country_code, "mobileNumber": national_number}
            )
        elif _EMAIL.fullmatch(normalized_contact):
            params.update({"flowType": "EMAIL", "email": normalized_contact})

        body = await self._request("POST", "send", params=params)
        code = self._business_code(body)
        if code != "200" or not self._message_success(body):
            raise OTPRejected("provider_rejected")
        data = body.get("data")
        verification_id = data.get("verificationId") if isinstance(data, dict) else None
        if not isinstance(verification_id, (str, int)) or isinstance(verification_id, bool):
            raise OTPProviderError("Identity provider returned an invalid response")
        verification_id = str(verification_id)
        if not verification_id or len(verification_id) > 128:
            raise OTPProviderError("Identity provider returned an invalid response")
        return self._reference(verification_id, normalized_contact)

    async def retry(self, provider_reference: str, retry_channel: str | None = None) -> str:
        raise OTPProviderError("Identity provider retry is unsupported")

    async def verify(self, provider_reference: str, otp: str, expected_contact: str) -> None:
        verification_id, bound_contact = self._decode_reference(provider_reference)
        try:
            expected_contact = self._canonical_contact(expected_contact)
            bound_contact = self._canonical_contact(bound_contact)
        except OTPRejected:
            raise OTPRejected("contact_mismatch") from None
        if bound_contact != expected_contact:
            raise OTPRejected("contact_mismatch")
        if not otp.isascii() or not otp.isdigit() or len(otp) != self._otp_length:
            raise OTPRejected("otp_rejected")
        try:
            body = await self._request(
                "GET",
                "validateOtp",
                params={"verificationId": verification_id, "code": otp},
            )
        except OTPHttpError as exc:
            if exc.http_status >= 500:
                raise OTPUncertain("Identity provider verification is uncertain") from None
            raise
        except OTPProviderError:
            raise OTPUncertain("Identity provider verification is uncertain") from None

        outer_code = self._code(body.get("responseCode"))
        data = body.get("data")
        nested_code = self._code(data.get("responseCode")) if isinstance(data, dict) else None
        if outer_code != nested_code:
            raise OTPUncertain("Identity provider verification is uncertain")
        code = outer_code
        if code in {str(value) for value in _EXPLICIT_OTP_FAILURES}:
            raise OTPRejected("otp_rejected")
        if code != "200" or not self._message_success(body):
            raise OTPUncertain("Identity provider verification is uncertain")
        if (
            not isinstance(data, dict)
            or data.get("verificationStatus") != "VERIFICATION_COMPLETED"
            or data.get("errorMessage") is not None
        ):
            raise OTPUncertain("Identity provider verification is uncertain")
        response_id = data.get("verificationId")
        if response_id is not None and str(response_id) != verification_id:
            raise OTPUncertain("Identity provider verification is uncertain")
        if not self._returned_contact_matches(data, bound_contact):
            raise OTPUncertain("Identity provider verification is uncertain")
