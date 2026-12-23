"""Mobile OTP registration with profile-bound challenge consumption."""

import base64
import hmac
from uuid import UUID, uuid4

from psycopg import IntegrityError

from grp_app.auth.login import (
    IdentityUnavailable,
    InvalidLogin,
    LoginService,
    log_send_failure,
    normalize_contact,
)
from grp_app.challenge_crypto import decrypt_request_id, encrypt_request_id
from grp_app.db.repositories import challenges, registration
from grp_app.identity_contracts import challenge_binding
from grp_app.providers.otp import OTPProviderError, OTPUncertain


class RegistrationService(LoginService):
    def _registration_binding(self, challenge_id: UUID, profile) -> bytes:
        return challenge_binding(
            self.binding_key,
            purpose="REGISTER",
            contact=profile.mobile,
            challenge_id=str(challenge_id),
            request=profile,
        )

    async def begin_registration(self, profile, client_ip: str) -> UUID:
        phone = normalize_contact(profile.mobile)
        email = normalize_contact(profile.email) if profile.email else None
        if not phone.startswith("+") or (email and email.startswith("+")):
            raise InvalidLogin
        if not self.provider.configured:
            raise IdentityUnavailable
        challenge_id = uuid4()
        async with self.pool.connection() as conn:
            async with conn.transaction():
                await challenges.reserve_issue(
                    conn, self._digest("contact", phone), self._digest("ip", client_ip)
                )
                if not await registration.valid_geography(conn, profile):
                    raise InvalidLogin
                duplicate = await registration.contact_collision(conn, phone, email)
                await challenges.create_challenge(
                    conn,
                    challenge_id,
                    None,
                    "SMS",
                    self._digest("contact", phone),
                    self._registration_binding(challenge_id, profile),
                    purpose="REGISTER",
                    sendable=not duplicate,
                )
        if duplicate:
            return challenge_id
        try:
            reference = await self.provider.send(phone)
            tagged_reference = self._protect_provider_reference(reference)
            protected = base64.b64encode(
                encrypt_request_id(
                    self.encryption_key, challenge_id, "REGISTER", tagged_reference
                )
            ).decode("ascii")
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    if not await challenges.set_provider_reference(conn, challenge_id, protected):
                        raise IdentityUnavailable
        except (OTPProviderError, ValueError) as exc:
            async with self.pool.connection() as conn:
                await challenges.mark_send_failed(conn, challenge_id)
            log_send_failure(challenge_id, exc)
        return challenge_id

    async def complete_registration(self, challenge_id: UUID, profile, otp: str) -> None:
        phone = normalize_contact(profile.mobile)
        email = normalize_contact(profile.email) if profile.email else None
        if not otp.isascii() or not otp.isdigit() or not 4 <= len(otp) <= 9:
            raise InvalidLogin
        async with self.pool.connection() as conn:
            async with conn.transaction():
                challenge = await challenges.claim_verification(conn, challenge_id, "REGISTER")
        if challenge is None:
            raise InvalidLogin
        provider_verified = False
        try:
            if (
                challenge["user_id"] is not None
                or not hmac.compare_digest(
                    bytes(challenge["contact_digest"]), self._digest("contact", phone)
                )
                or not hmac.compare_digest(
                    bytes(challenge["binding_digest"]),
                    self._registration_binding(challenge_id, profile),
                )
            ):
                raise InvalidLogin
            reference = decrypt_request_id(
                self.encryption_key,
                challenge_id,
                "REGISTER",
                base64.b64decode(challenge["provider_reference"], validate=True),
            )
            reference = self._provider_reference_for_active_provider(reference)
            await self.provider.verify(reference, otp, phone)
            provider_verified = True
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    contact_locks = [self._digest("register", phone)]
                    if email:
                        contact_locks.append(self._digest("register", email))
                    await registration.lock_contacts(conn, contact_locks)
                    if not await registration.valid_geography(conn, profile):
                        raise InvalidLogin
                    if await registration.contact_collision(conn, phone, email):
                        raise InvalidLogin
                    if not await challenges.consume_registration(conn, challenge_id):
                        raise InvalidLogin
                    user_id = await registration.create_citizen(conn, profile, phone, email)
                    if not await challenges.link_registration(conn, challenge_id, user_id):
                        raise InvalidLogin
                    await registration.audit_registration(conn, user_id)
        except (OTPProviderError, ValueError, InvalidLogin, IntegrityError) as exc:
            async with self.pool.connection() as conn:
                async with conn.transaction():
                    await challenges.release_verification(
                        conn,
                        challenge_id,
                        uncertain=provider_verified or isinstance(exc, OTPUncertain),
                    )
                    await challenges.audit_failed_verification(
                        conn, challenge_id, None, "REGISTER_VERIFY_FAILED"
                    )
            raise InvalidLogin from None
