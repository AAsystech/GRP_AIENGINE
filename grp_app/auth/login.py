"""Bound, replay-resistant MSG91 login for the consolidated schema."""

import base64
import hashlib
import hmac
import logging
import re
from uuid import UUID, uuid4

from grp_app.challenge_crypto import decrypt_request_id, encrypt_request_id
from grp_app.db.repositories import challenges
from grp_app.db.repositories.identity import session_principal
from grp_app.identity_contracts import (
    challenge_binding,
    new_session_token,
    normalize_email,
    session_digest,
)
from grp_app.providers.otp import OTPHttpError, OTPProvider, OTPProviderError, OTPRejected, OTPUncertain

logger = logging.getLogger("uvicorn.error")
_PROVIDER_REFERENCE_PREFIX = "grp-otp-v1:"
_OTP_PROVIDER_IDS = frozenset({"msg91", "message_central"})


def log_send_failure(challenge_id: UUID, error: Exception) -> None:
    allowed = {
        "widget_request_not_allowed",
        "widget_not_found",
        "widget_disabled",
        "widget_id_invalid",
        "authentication",
        "captcha_configuration",
        "widget_configuration",
        "account_limit",
        "rate_limit",
        "template_configuration",
        "identifier",
        "expired",
        "otp_rejected",
        "provider_rejected",
    }
    category = (
        error.category if isinstance(error, (OTPRejected, OTPHttpError)) else "unavailable"
    )
    if not isinstance(category, str) or category not in allowed:
        category = "unavailable"
    status = error.http_status if isinstance(error, OTPHttpError) else None
    if not isinstance(status, int) or isinstance(status, bool) or not 100 <= status <= 599:
        status = None
    logger.warning(
        "identity_provider operation=send category=%s provider_status=%s correlation_id=%s",
        category,
        status,
        challenge_id,
    )


class InvalidLogin(Exception):
    pass


class IdentityUnavailable(Exception):
    pass


def normalize_contact(value: str) -> str:
    value = value.strip()
    if value.startswith("+"):
        value = re.sub(r"[ ()-]", "", value)
        if not (re.fullmatch(r"\+91[0-9]{10}", value) or re.fullmatch(r"\+1[0-9]{10}", value)):
            raise InvalidLogin
        return value
    try:
        return normalize_email(value).casefold()
    except ValueError:
        raise InvalidLogin from None


class LoginService:
    def __init__(self, pool, provider: OTPProvider, config):
        self.pool, self.provider = pool, provider
        self.binding_key = base64.b64decode(
            config.identity_binding_hmac_key.get_secret_value(), altchars=b"-_"
        )
        self.encryption_key = base64.b64decode(
            config.identity_challenge_encryption_key.get_secret_value(), altchars=b"-_"
        )
        self.session_key = base64.b64decode(
            config.identity_session_hmac_key.get_secret_value(), altchars=b"-_"
        )

    def _protect_provider_reference(self, reference: str) -> str:
        provider_id = getattr(self.provider, "provider_id", "msg91")
        if provider_id not in _OTP_PROVIDER_IDS or not reference:
            raise ValueError("Invalid OTP provider reference")
        return f"{_PROVIDER_REFERENCE_PREFIX}{provider_id}:{reference}"

    def _provider_reference_for_active_provider(self, reference: str) -> str:
        if reference.startswith(_PROVIDER_REFERENCE_PREFIX):
            provider_id, separator, provider_reference = reference[
                len(_PROVIDER_REFERENCE_PREFIX) :
            ].partition(":")
            if not separator or provider_id not in _OTP_PROVIDER_IDS or not provider_reference:
                raise OTPUncertain("Identity provider verification is uncertain")
        else:
            # Challenges issued before provider tags were introduced used MSG91.
            provider_id, provider_reference = "msg91", reference
        active_provider_id = getattr(self.provider, "provider_id", "msg91")
        if provider_id != active_provider_id:
            raise OTPUncertain("Identity provider verification is uncertain")
        return provider_reference

    def _digest(self, scope: str, value: str) -> bytes:
        return hmac.digest(
            self.binding_key, scope.encode("ascii") + b"\0" + value.encode("utf-8"), hashlib.sha256
        )

    def _binding(self, challenge_id: UUID, contact: str, user_id: int | None) -> bytes:
        binding = challenge_binding(
            self.binding_key, purpose="LOGIN", contact=contact, challenge_id=str(challenge_id)
        )
        return hmac.digest(
            self.binding_key,
            b"login-account-v1\0" + binding + str(user_id).encode(),
            hashlib.sha256,
        )

    async def begin(self, raw_contact: str, client_ip: str) -> UUID:
        contact = normalize_contact(raw_contact)
        if not self.provider.configured:
            raise IdentityUnavailable
        challenge_id = uuid4()
        async with self.pool.connection() as conn:
            async with conn.transaction():
                await challenges.reserve_issue(
                    conn, self._digest("contact", contact), self._digest("ip", client_ip)
                )
                account = await challenges.lookup_login(
                    conn, contact, contact_digest=self._digest("contact", contact)
                )
                user_id = account["user_id"] if account else None
                await challenges.create_challenge(
                    conn,
                    challenge_id,
                    user_id,
                    "SMS" if contact.startswith("+") else "EMAIL",
                    self._digest("contact", contact),
                    self._binding(challenge_id, contact, user_id),
                )
        if user_id is None:
            return challenge_id
        try:
            reference = await self.provider.send(contact)
            tagged_reference = self._protect_provider_reference(reference)
            protected = base64.b64encode(
                encrypt_request_id(self.encryption_key, challenge_id, "LOGIN", tagged_reference)
            ).decode("ascii")
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    if not await challenges.set_provider_reference(conn, challenge_id, protected):
                        raise IdentityUnavailable
        except (OTPProviderError, ValueError) as exc:
            async with self.pool.connection() as conn:
                await challenges.mark_send_failed(conn, challenge_id)
            log_send_failure(challenge_id, exc)
            # Both unknown accounts and provider rejections get the same public response.
        return challenge_id

    async def verify(self, challenge_id: UUID, raw_contact: str, otp: str) -> tuple[str, str]:
        contact = normalize_contact(raw_contact)
        if not otp.isascii() or not otp.isdigit() or not 4 <= len(otp) <= 9:
            raise InvalidLogin
        async with self.pool.connection() as conn:
            async with conn.transaction():
                challenge = await challenges.claim_verification(conn, challenge_id)
        if challenge is None:
            raise InvalidLogin
        provider_verified = False
        try:
            user_id = challenge["user_id"]
            if not hmac.compare_digest(
                bytes(challenge["contact_digest"]), self._digest("contact", contact)
            ) or not hmac.compare_digest(
                bytes(challenge["binding_digest"]), self._binding(challenge_id, contact, user_id)
            ):
                raise InvalidLogin
            reference = decrypt_request_id(
                self.encryption_key,
                challenge_id,
                "LOGIN",
                base64.b64decode(challenge["provider_reference"], validate=True),
            )
            reference = self._provider_reference_for_active_provider(reference)
            await self.provider.verify(reference, otp, contact)
            provider_verified = True
            token = new_session_token()
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    account = await challenges.lookup_login(
                        conn, contact, contact_digest=self._digest("contact", contact), lock=True
                    )
                    if not account or account["user_id"] != user_id:
                        raise InvalidLogin
                    if not await challenges.consume_challenge(conn, challenge_id, user_id):
                        raise InvalidLogin
                    await challenges.create_login_session(
                        conn, user_id, account["type_code"], session_digest(token, self.session_key)
                    )
            landing = {"CITIZEN": "citizen", "GOVT_EMP": "officer", "SYSTEM_USER": "administrator"}[
                account["type_code"]
            ]
            return token, landing
        except (OTPProviderError, ValueError, InvalidLogin) as exc:
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    await challenges.release_verification(
                        conn,
                        challenge_id,
                        uncertain=provider_verified or isinstance(exc, OTPUncertain),
                    )
                    await challenges.audit_failed_verification(
                        conn, challenge_id, challenge["user_id"]
                    )
            raise InvalidLogin from None

    def _email_binding(self, challenge_id: UUID, user_id: int, email: str, session: bytes) -> bytes:
        material = (
            b"email-link-v1\0"
            + challenge_id.bytes
            + str(user_id).encode("ascii")
            + b"\0"
            + self._digest("contact", email)
            + session
        )
        return hmac.digest(self.binding_key, material, hashlib.sha256)

    async def email_is_verified(self, conn, user_id: int, email: str | None) -> bool:
        if not email:
            return False
        try:
            normalized = normalize_contact(email)
        except InvalidLogin:
            return False
        if normalized.startswith("+"):
            return False
        return await challenges.verified_email_exists(
            conn, user_id, self._digest("contact", normalized)
        )

    async def _current_citizen(self, conn, user_id: int, session: bytes) -> None:
        principal = await session_principal(conn, session)
        if (
            not principal
            or principal["user_id"] != user_id
            or principal["type_code"] != "CITIZEN"
            or principal["authentication_method"] != "OTP"
        ):
            raise InvalidLogin

    async def begin_email(self, user_id: int, session: bytes, client_ip: str) -> UUID:
        if not self.provider.configured:
            raise IdentityUnavailable
        challenge_id = uuid4()
        async with self.pool.connection() as conn:
            async with conn.transaction():
                await self._current_citizen(conn, user_id, session)
                raw_email = await challenges.current_email(conn, user_id, lock=True)
                if not raw_email:
                    raise InvalidLogin
                email = normalize_contact(raw_email)
                if email.startswith("+"):
                    raise InvalidLogin
                await challenges.reserve_issue(
                    conn, self._digest("contact", email), self._digest("ip", client_ip)
                )
                await challenges.create_challenge(
                    conn,
                    challenge_id,
                    user_id,
                    "EMAIL",
                    self._digest("contact", email),
                    self._email_binding(challenge_id, user_id, email, session),
                    "LINK",
                )
        try:
            reference = await self.provider.send(email)
            tagged_reference = self._protect_provider_reference(reference)
            protected = base64.b64encode(
                encrypt_request_id(self.encryption_key, challenge_id, "LINK", tagged_reference)
            ).decode("ascii")
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    if not await challenges.set_provider_reference(conn, challenge_id, protected):
                        raise IdentityUnavailable
        except (OTPProviderError, ValueError) as exc:
            async with self.pool.connection() as conn:
                await challenges.mark_send_failed(conn, challenge_id)
            log_send_failure(challenge_id, exc)
            raise IdentityUnavailable from None
        return challenge_id

    async def verify_email(
        self, user_id: int, session: bytes, challenge_id: UUID, otp: str
    ) -> None:
        if not otp.isascii() or not otp.isdigit() or not 4 <= len(otp) <= 9:
            raise InvalidLogin
        async with self.pool.connection() as conn:
            async with conn.transaction():
                await self._current_citizen(conn, user_id, session)
                challenge = await challenges.claim_verification(conn, challenge_id, "LINK", user_id)
        if challenge is None:
            raise InvalidLogin
        provider_verified = False
        try:
            async with self.pool.connection() as conn:
                raw_email = await challenges.current_email(conn, user_id)
            if challenge["user_id"] != user_id or not raw_email:
                raise InvalidLogin
            email = normalize_contact(raw_email)
            if not hmac.compare_digest(
                bytes(challenge["contact_digest"]), self._digest("contact", email)
            ) or not hmac.compare_digest(
                bytes(challenge["binding_digest"]),
                self._email_binding(challenge_id, user_id, email, session),
            ):
                raise InvalidLogin
            reference = decrypt_request_id(
                self.encryption_key,
                challenge_id,
                "LINK",
                base64.b64decode(challenge["provider_reference"], validate=True),
            )
            reference = self._provider_reference_for_active_provider(reference)
            await self.provider.verify(reference, otp, email)
            provider_verified = True
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    await self._current_citizen(conn, user_id, session)
                    current = await challenges.current_email(conn, user_id, lock=True)
                    if not current or normalize_contact(current) != email:
                        raise InvalidLogin
                    if not await challenges.consume_challenge(conn, challenge_id, user_id, "LINK"):
                        raise InvalidLogin
                    await challenges.audit_email_verified(conn, user_id, challenge_id)
        except (OTPProviderError, ValueError, InvalidLogin) as exc:
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    await challenges.release_verification(
                        conn,
                        challenge_id,
                        uncertain=provider_verified or isinstance(exc, OTPUncertain),
                    )
                    await challenges.audit_failed_verification(
                        conn, challenge_id, challenge["user_id"], "EMAIL_VERIFY_FAILED"
                    )
            raise InvalidLogin from None
