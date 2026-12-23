"""Message Central VerifyNow OTP provider with bounded, sanitized responses."""

import base64
import json
import logging
import re

import httpx

from grp_app.providers.otp import OTPHttpError, OTPProvider, OTPProviderError, OTPRejected, OTPUncertain

_BASE_URL = "https://cpaas.messagecentral.com/verification/v3"
_MAX_RESPONSE_BYTES = 16_384
_MOBILE = re.compile(r"^\+(91|1)([0-9]{10})$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_EXPLICIT_OTP_FAILURES = {700, 702, 703, 705, 800}


class _SensitiveHttpLogFilter(logging.Filter):
    """Remove request query strings and auth tokens from HTTP client debug logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        message = re.sub(r"\?[^\s\"'<>]*", "?<redacted>", message)
        message = re.sub(r"(?i)(authtoken[=:]\s*)[^\s,\"']+", r"\1<redacted>", message)
        record.msg = message
        record.args = ()
        return True


for _logger_name in ("httpx", "httpcore"):
    _logger = logging.getLogger(_logger_name)
    if not any(isinstance(item, _SensitiveHttpLogFilter) for item in _logger.filters):
        _logger.addFilter(_SensitiveHttpLogFilter())


class AsyncMessageCentral(OTPProvider):
    """Async adapter for Message Central's VerifyNow SMS and email APIs."""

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

    async def send(self, normalized_contact: str) -> str:
        params = {"otpLength": self._otp_length}
        mobile = _MOBILE.fullmatch(normalized_contact)
        if mobile:
            country_code, national_number = mobile.groups()
            params.update(
                {"flowType": "SMS", "countryCode": country_code, "mobileNumber": national_number}
            )
        elif _EMAIL.fullmatch(normalized_contact):
            params.update({"flowType": "EMAIL", "email": normalized_contact})
        else:
            raise OTPRejected("identifier")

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
        if bound_contact != expected_contact:
            raise OTPRejected("contact_mismatch")
        if not otp.isascii() or not otp.isdigit() or not 4 <= len(otp) <= 9:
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

        code = self._business_code(body)
        if code in {str(value) for value in _EXPLICIT_OTP_FAILURES}:
            raise OTPRejected("otp_rejected")
        if code != "200" or not self._message_success(body):
            raise OTPUncertain("Identity provider verification is uncertain")
        data = body.get("data")
        if not isinstance(data, dict) or data.get("verificationStatus") != "VERIFICATION_COMPLETED":
            raise OTPUncertain("Identity provider verification is uncertain")
        response_id = data.get("verificationId")
        if response_id is not None and str(response_id) != verification_id:
            raise OTPRejected("verification_id_mismatch")
        returned_contact = data.get("mobileNumber") or data.get("email") or data.get("emailAddress")
        if returned_contact is not None and returned_contact != bound_contact:
            raise OTPRejected("contact_mismatch")
