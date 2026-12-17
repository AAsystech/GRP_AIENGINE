"""Database-backed citizen registration and login, with a real provider boundary."""
from __future__ import annotations

import hashlib
import hmac
import logging
import uuid
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from grp_app.challenge_crypto import ChallengeProtectionError, decrypt_request_id, encrypt_request_id
from grp_app.identity_contracts import (ProfileUpdate, RegistrationRequest, challenge_binding, new_session_token,
                                        normalize_email, normalize_mobile, session_digest)
from grp_app.providers import MSG91Client, ProviderError, SAFE_PROVIDER_MARKERS

logger = logging.getLogger('uvicorn.error')


def _diagnostic(correlation: uuid.UUID, operation: str, category: str, *,
                provider_status: int | None = None, business_status: str = 'unknown',
                sqlstate: str | None = None, markers: tuple[str, ...] = ()) -> None:
    # Only caller-selected constants, an integer status, SQLSTATE and a random UUID
    # are logged. Never interpolate provider text, exceptions or request data.
    safe_markers = ','.join(sorted(set(markers) & SAFE_PROVIDER_MARKERS)) or 'none'
    logger.warning('identity correlation_id=%s operation=%s category=%s provider_status=%s business_status=%s sqlstate=%s markers=%s',
                   correlation, operation, category, provider_status if provider_status is not None else 'unavailable',
                   business_status, sqlstate or 'unavailable', safe_markers)


def _sqlstate(exc: SQLAlchemyError) -> str | None:
    value = getattr(getattr(exc, 'orig', None), 'sqlstate', None)
    return value if isinstance(value, str) and len(value) == 5 and value.isascii() and value.isalnum() else None


class IdentityFailure(Exception):
    def __init__(self, code: str, correlation_id: uuid.UUID | None = None):
        self.code = code
        self.correlation_id = correlation_id
        super().__init__(code)


class CitizenIdentity:
    def __init__(self, engine: Engine, provider: MSG91Client, encryption_key: bytes,
                 binding_key: bytes, session_key: bytes):
        self.engine, self.provider = engine, provider
        self.encryption_key, self.binding_key, self.session_key = encryption_key, binding_key, session_key

    def _digest(self, scope: str, value: str) -> bytes:
        return hmac.digest(self.binding_key, f'grp-rate-v1\0{scope}\0{value}'.encode(), hashlib.sha256)

    @staticmethod
    def _context(connection, correlation: uuid.UUID, actor: int | None = None):
        connection.execute(text("SELECT set_config('grp.correlation_id',:value,true)"), {'value': str(correlation)})
        connection.execute(text("SELECT set_config('grp.actor_user_id',:value,true)"), {'value': str(actor) if actor else ''})

    def _failure(self, correlation: uuid.UUID, reason: str) -> None:
        # Denied operations have no successful transaction to attach an audit to.
        try:
            with self.engine.begin() as connection:
                connection.execute(text('SELECT grp_audit.record_auth_failure(:correlation,:reason)'),
                                   {'correlation': correlation, 'reason': reason})
        except SQLAlchemyError as exc:
            _diagnostic(correlation, 'audit_failure', 'database', sqlstate=_sqlstate(exc))
            raise IdentityFailure('unavailable') from None

    @staticmethod
    def _contact(value: str) -> tuple[str, str]:
        return ('EMAIL', normalize_email(value)) if '@' in value else ('SMS', normalize_mobile(value))

    def _throttle(self, connection, contact: str, ip: str) -> None:
        for scope, value, limit in (('CONTACT', contact, 5), ('IP', ip, 30), ('GLOBAL', 'all', 300)):
            result = connection.execute(text('''INSERT INTO grp.auth_rate_limits(scope,key_hmac,window_start,attempts)
                VALUES (:scope,:key,date_bin(interval '15 minutes',now(),timestamptz '2000-01-01 00:00:00+00'),1)
                ON CONFLICT (scope,key_hmac,window_start) DO UPDATE SET attempts=grp.auth_rate_limits.attempts+1
                  WHERE grp.auth_rate_limits.attempts < :limit AND
                    (grp.auth_rate_limits.blocked_until IS NULL OR grp.auth_rate_limits.blocked_until <= now())
                RETURNING attempts'''), {'scope': scope, 'key': self._digest(scope, value), 'limit': limit}).first()
            if result is None:
                raise IdentityFailure('rate_limit')

    def _recent_user(self, connection, token: str, lock: bool = False) -> int:
        digest = session_digest(token, self.session_key)
        query = '''SELECT u.user_id FROM grp.auth_sessions s JOIN grp.users u ON u.user_id=s.user_id
            WHERE s.token_digest=:digest AND s.revoked_at IS NULL AND s.expires_at>now()
              AND s.created_at>now()-interval '15 minutes' AND u.account_state='ACTIVE'
              AND u.is_active IS TRUE AND u.user_type='1'
              AND NOT EXISTS (SELECT 1 FROM grp.staff_profiles sp WHERE sp.user_id=u.user_id)'''
        row = connection.execute(text(query + (' FOR UPDATE OF s' if lock else '')), {'digest': digest}).first()
        if not row:
            raise IdentityFailure('unauthorized')
        return row.user_id

    def _binding(self, purpose: str, contact: str, challenge: uuid.UUID,
                 registration: RegistrationRequest | None, session_token: str | None) -> bytes:
        binding = challenge_binding(self.binding_key, purpose=purpose, contact=contact,
                                    challenge_id=str(challenge), request=registration)
        if purpose == 'LINK':
            if not session_token:
                raise IdentityFailure('unauthorized')
            binding = hmac.digest(self.binding_key, b'grp-link-session-v1\0' + binding +
                                  session_digest(session_token, self.session_key), hashlib.sha256)
        return binding

    def begin(self, purpose: str, contact: str, ip: str, registration: RegistrationRequest | None = None,
              session_token: str | None = None) -> uuid.UUID:
        if purpose not in {'REGISTER', 'LOGIN', 'LINK', 'STAFF_VERIFY', 'CITIZEN_VERIFY'}:
            raise IdentityFailure('invalid')
        try:
            channel, normalized = self._contact(contact)
        except ValueError:
            raise IdentityFailure('invalid') from None
        if purpose == 'REGISTER' and (channel != 'SMS' or registration is None or registration.mobile != normalized):
            raise IdentityFailure('invalid')
        challenge = uuid.uuid4()
        correlation = uuid.uuid4()
        binding = self._binding(purpose, normalized, challenge, registration, session_token)
        try:
            with self.engine.begin() as connection:
                user_id = self._recent_user(connection, session_token, lock=True) if purpose == 'LINK' and session_token else None
                if purpose == 'LINK':
                    pending = connection.execute(text('''SELECT 1 FROM grp.user_contacts WHERE user_id=:user
                        AND channel='EMAIL' AND normalized_value=:contact AND verified_at IS NULL AND retired_at IS NULL'''),
                        {'user': user_id, 'contact': normalized}).first()
                    if channel != 'EMAIL' or not pending:
                        raise IdentityFailure('invalid')
                if purpose == 'STAFF_VERIFY':
                    user_id = connection.execute(text('''SELECT u.user_id FROM grp.users u
                        JOIN grp.staff_profiles s ON s.user_id=u.user_id
                        JOIN grp.user_contacts c ON c.user_id=u.user_id
                        WHERE c.normalized_value=:contact AND c.channel=:channel
                          AND c.retired_at IS NULL AND c.verified_at IS NULL
                          AND u.account_state='PENDING' AND u.user_type='2'
                          AND s.employment_status='PENDING' LIMIT 1 FOR UPDATE OF u'''),
                        {'contact': normalized, 'channel': channel}).scalar_one_or_none()
                    if user_id is None:
                        raise IdentityFailure('invalid')
                if purpose == 'CITIZEN_VERIFY':
                    user_id = connection.execute(text('''SELECT u.user_id FROM grp.users u
                        JOIN grp.user_contacts c ON c.user_id=u.user_id
                        JOIN grp.user_addresses a ON a.user_id=u.user_id AND a.valid_to IS NULL
                        WHERE c.normalized_value=:contact AND c.channel='SMS'
                          AND c.retired_at IS NULL AND c.verified_at IS NULL
                          AND u.account_state='PENDING' AND u.user_type='1' LIMIT 1 FOR UPDATE OF u'''),
                        {'contact': normalized}).scalar_one_or_none()
                    if user_id is None:
                        raise IdentityFailure('invalid')
                self._throttle(connection, normalized, ip)
                connection.execute(text('''INSERT INTO grp.auth_challenges
                    (challenge_id,user_id,purpose,channel,contact_hmac,binding_hmac,key_id,state,expires_at)
                    VALUES (:id,:user,:purpose,:channel,:contact,:binding,'v1','PENDING',now()+interval '10 minutes')'''),
                    {'id': challenge, 'purpose': purpose, 'channel': channel,
                     'user': user_id, 'contact': self._digest('CONTACT', normalized), 'binding': binding})
        except IdentityFailure as exc:
            self._failure(correlation, 'RATE_LIMIT' if exc.code == 'rate_limit' else 'INVALID')
            raise exc
        except SQLAlchemyError as exc:
            _diagnostic(correlation, 'challenge_create', 'database', sqlstate=_sqlstate(exc))
            raise IdentityFailure('unavailable') from None
        stage = 'provider_send'
        try:
            # Widget identifiers use country code plus digits, without the leading +.
            provider_id = self.provider.send(normalized[1:] if channel == 'SMS' else normalized)
            provider_status = getattr(self.provider, 'last_http_status', None)
            stage = 'challenge_encrypt'
            protected = encrypt_request_id(self.encryption_key, challenge, purpose, provider_id)
            stage = 'challenge_store_provider_handle'
            with self.engine.begin() as connection:
                result = connection.execute(text('''UPDATE grp.auth_challenges SET provider_request_ciphertext=:protected
                    WHERE challenge_id=:id AND state='PENDING' AND expires_at>now()'''),
                    {'protected': protected, 'id': challenge})
                if result.rowcount != 1:
                    raise IdentityFailure('unavailable')
        except (ProviderError, ChallengeProtectionError, SQLAlchemyError, IdentityFailure) as exc:
            if isinstance(exc, ProviderError):
                _diagnostic(correlation, stage, exc.category, provider_status=exc.http_status,
                            business_status=exc.business_status, markers=exc.markers)
            elif isinstance(exc, SQLAlchemyError):
                _diagnostic(correlation, stage, 'database', provider_status=locals().get('provider_status'),
                            business_status='accepted' if stage != 'provider_send' else 'unknown', sqlstate=_sqlstate(exc))
            else:
                _diagnostic(correlation, stage, 'encryption' if isinstance(exc, ChallengeProtectionError) else 'state',
                            provider_status=locals().get('provider_status'),
                            business_status='accepted' if stage != 'provider_send' else 'unknown')
            try:
                with self.engine.begin() as connection:
                    connection.execute(text("UPDATE grp.auth_challenges SET state='UNCERTAIN' WHERE challenge_id=:id AND state='PENDING'"), {'id': challenge})
                self._failure(correlation, 'PROVIDER')
            except SQLAlchemyError as audit_exc:
                _diagnostic(correlation, 'mark_uncertain', 'database', sqlstate=_sqlstate(audit_exc))
            except IdentityFailure:
                pass
            raise IdentityFailure('unavailable') from None
        return challenge

    def begin_staff_verification(self, contact: str, ip: str) -> uuid.UUID:
        """Send an OTP only for a pending staff contact; mask unknown accounts."""
        try:
            channel, normalized = self._contact(contact)
        except ValueError:
            raise IdentityFailure('invalid') from None
        try:
            with self.engine.connect() as connection:
                pending = connection.execute(text('''SELECT 1 FROM grp.users u
                    JOIN grp.staff_profiles s ON s.user_id=u.user_id
                    JOIN grp.user_contacts c ON c.user_id=u.user_id
                    WHERE c.normalized_value=:contact AND c.channel=:channel
                      AND c.retired_at IS NULL AND c.verified_at IS NULL
                      AND u.account_state='PENDING' AND u.user_type='2'
                      AND s.employment_status='PENDING' LIMIT 1'''),
                    {'contact': normalized, 'channel': channel}).first()
            if pending:
                return self.begin('STAFF_VERIFY', normalized, ip)
            correlation = uuid.uuid4()
            with self.engine.begin() as connection:
                self._throttle(connection, normalized, ip)
            self._failure(correlation, 'INVALID')
            return uuid.uuid4()
        except IdentityFailure:
            raise
        except SQLAlchemyError as exc:
            _diagnostic(uuid.uuid4(), 'staff_verification_challenge', 'database', sqlstate=_sqlstate(exc))
            raise IdentityFailure('unavailable') from None

    def begin_provisioned_citizen_verification(self, contact: str, ip: str) -> uuid.UUID:
        """Send an SMS OTP only for a pending administrator-provisioned citizen."""
        try:
            channel, normalized = self._contact(contact)
        except ValueError:
            raise IdentityFailure('invalid') from None
        if channel != 'SMS':
            raise IdentityFailure('invalid')
        try:
            with self.engine.connect() as connection:
                pending = connection.execute(text('''SELECT 1 FROM grp.users u
                    JOIN grp.user_contacts c ON c.user_id=u.user_id AND c.channel='SMS'
                    JOIN grp.user_addresses a ON a.user_id=u.user_id AND a.valid_to IS NULL
                    WHERE c.normalized_value=:contact AND c.retired_at IS NULL AND c.verified_at IS NULL
                      AND u.account_state='PENDING' AND u.user_type='1' LIMIT 1'''),
                    {'contact':normalized}).first()
            if pending:
                return self.begin('CITIZEN_VERIFY', normalized, ip)
            correlation = uuid.uuid4()
            with self.engine.begin() as connection:
                self._throttle(connection, normalized, ip)
            self._failure(correlation, 'INVALID')
            return uuid.uuid4()
        except IdentityFailure:
            raise
        except SQLAlchemyError as exc:
            _diagnostic(uuid.uuid4(), 'citizen_verification_challenge', 'database', sqlstate=_sqlstate(exc))
            raise IdentityFailure('unavailable') from None

    def verify_provisioned_citizen(self, challenge: uuid.UUID, contact: str, otp: str) -> None:
        try:
            channel, normalized = self._contact(contact)
        except ValueError:
            self._failure(uuid.uuid4(), 'INVALID')
            raise IdentityFailure('invalid') from None
        if channel != 'SMS':
            self._failure(uuid.uuid4(), 'INVALID')
            raise IdentityFailure('invalid')
        correlation = uuid.uuid4()
        try:
            with self.engine.connect() as connection:
                user_id = connection.execute(text('''SELECT c.user_id FROM grp.auth_challenges h
                    JOIN grp.user_contacts c ON c.user_id=h.user_id AND c.channel='SMS'
                      AND c.normalized_value=:contact AND c.retired_at IS NULL AND c.verified_at IS NULL
                    JOIN grp.users u ON u.user_id=c.user_id AND u.account_state='PENDING' AND u.user_type='1'
                    JOIN grp.user_addresses a ON a.user_id=u.user_id AND a.valid_to IS NULL
                    WHERE h.challenge_id=:id AND h.purpose='CITIZEN_VERIFY' AND h.channel='SMS'
                      AND h.state='PENDING' AND h.expires_at>now()
                      AND h.contact_hmac=:contact_hmac LIMIT 1'''),
                    {'contact':normalized,'id':challenge,'contact_hmac':self._digest('CONTACT',normalized)}).scalar_one_or_none()
            if user_id is None:
                self._failure(correlation, 'INVALID')
                raise IdentityFailure('invalid')
            verified_contact, correlation = self._verify(challenge,'CITIZEN_VERIFY',normalized,otp)
            with self.engine.begin() as connection:
                self._context(connection,correlation,user_id)
                updated = connection.execute(text('''UPDATE grp.user_contacts SET verified_at=now()
                    WHERE user_id=:user AND channel='SMS' AND normalized_value=:contact
                      AND verified_at IS NULL AND retired_at IS NULL'''),
                    {'user':user_id,'contact':verified_contact})
                if updated.rowcount != 1:
                    raise IdentityFailure('invalid')
                connection.execute(text('SELECT grp_api.activate_provisioned_citizen(:user,:challenge)'),
                    {'user':user_id,'challenge':challenge})
        except (IdentityFailure, SQLAlchemyError) as exc:
            if isinstance(exc, SQLAlchemyError):
                _diagnostic(correlation,'citizen_verification_commit','database',sqlstate=_sqlstate(exc))
                self._failure(correlation,'INVALID')
                raise IdentityFailure('unavailable') from None
            raise

    def verify_staff_contact(self, challenge: uuid.UUID, contact: str, otp: str) -> bool:
        """Verify one staff contact; activate only after independent SMS and email proof."""
        try:
            channel, normalized = self._contact(contact)
        except ValueError:
            self._failure(uuid.uuid4(), 'INVALID')
            raise IdentityFailure('invalid') from None
        correlation = uuid.uuid4()
        try:
            with self.engine.connect() as connection:
                user_id = connection.execute(text('''SELECT c.user_id FROM grp.auth_challenges h
                    JOIN grp.user_contacts c ON c.user_id=h.user_id AND c.normalized_value=:contact
                      AND c.channel=:channel AND c.retired_at IS NULL AND c.verified_at IS NULL
                    JOIN grp.users u ON u.user_id=c.user_id AND u.account_state='PENDING' AND u.user_type='2'
                    JOIN grp.staff_profiles s ON s.user_id=u.user_id AND s.employment_status='PENDING'
                    WHERE h.challenge_id=:id AND h.purpose='STAFF_VERIFY' AND h.channel=:channel
                      AND h.state='PENDING' AND h.expires_at>now()
                      AND h.contact_hmac=:contact_hmac LIMIT 1'''),
                    {'contact': normalized, 'channel': channel, 'id': challenge,
                     'contact_hmac': self._digest('CONTACT', normalized)}).scalar_one_or_none()
            if user_id is None:
                self._failure(correlation, 'INVALID')
                raise IdentityFailure('invalid')
            verified_contact, correlation = self._verify(challenge, 'STAFF_VERIFY', normalized, otp)
            with self.engine.begin() as connection:
                account = connection.execute(text('''SELECT u.user_id FROM grp.users u
                    JOIN grp.staff_profiles s ON s.user_id=u.user_id
                    WHERE u.user_id=:user AND u.account_state='PENDING' AND u.user_type='2'
                      AND s.employment_status='PENDING' FOR UPDATE OF u'''), {'user': user_id}).scalar_one_or_none()
                if account is None:
                    raise IdentityFailure('invalid')
                self._context(connection, correlation, user_id)
                updated = connection.execute(text('''UPDATE grp.user_contacts SET verified_at=now()
                    WHERE user_id=:user AND channel=:channel AND normalized_value=:contact
                      AND verified_at IS NULL AND retired_at IS NULL'''),
                    {'user': user_id, 'channel': channel, 'contact': verified_contact})
                if updated.rowcount != 1:
                    raise IdentityFailure('invalid')
                both_verified = connection.execute(text('SELECT grp_api.activate_verified_staff(:user,:challenge)'),
                    {'user':user_id,'challenge':challenge}).scalar_one()
            return bool(both_verified)
        except (IdentityFailure, SQLAlchemyError) as exc:
            if isinstance(exc, SQLAlchemyError):
                _diagnostic(correlation, 'staff_verification_commit', 'database', sqlstate=_sqlstate(exc))
                self._failure(correlation, 'INVALID')
                raise IdentityFailure('unavailable') from None
            raise

    def _verify(self, challenge: uuid.UUID, purpose: str, contact: str, otp: str,
                registration: RegistrationRequest | None = None, session_token: str | None = None) -> tuple[str, uuid.UUID]:
        correlation = uuid.uuid4()
        if not otp.isascii() or not otp.isdigit() or not 4 <= len(otp) <= 9:
            self._failure(correlation, 'INVALID')
            raise IdentityFailure('invalid')
        stage = 'challenge_acquire'
        try:
            _, normalized = self._contact(contact)
            binding = self._binding(purpose, normalized, challenge, registration, session_token)
            with self.engine.begin() as connection:
                row = connection.execute(text('''UPDATE grp.auth_challenges SET state='VERIFYING',attempts=attempts+1
                    WHERE challenge_id=:id AND purpose=:purpose AND state='PENDING' AND expires_at>now()
                      AND provider_request_ciphertext IS NOT NULL AND contact_hmac=:contact AND binding_hmac=:binding
                    RETURNING provider_request_ciphertext'''),
                    {'id': challenge, 'purpose': purpose, 'contact': self._digest('CONTACT', normalized), 'binding': binding}).first()
            if row is None:
                _diagnostic(correlation, stage, 'challenge_unavailable')
                self._failure(correlation, 'INVALID')
                raise IdentityFailure('invalid')
            stage = 'challenge_decrypt'
            provider_id = decrypt_request_id(self.encryption_key, challenge, purpose, bytes(row[0]))
            stage = 'provider_verify'
            token = self.provider.verify(provider_id, otp)
            stage = 'provider_verify_access_token'
            self.provider.verify_access_token(token, normalized)
            return normalized, correlation
        except (ValueError, ChallengeProtectionError, ProviderError, SQLAlchemyError) as exc:
            if isinstance(exc, ProviderError):
                _diagnostic(correlation, stage, exc.category, provider_status=exc.http_status,
                            business_status=exc.business_status, markers=exc.markers)
            elif isinstance(exc, SQLAlchemyError):
                _diagnostic(correlation, stage, 'database', sqlstate=_sqlstate(exc))
            else:
                _diagnostic(correlation, stage, 'encryption' if isinstance(exc, ChallengeProtectionError) else 'invalid')
            provider_unavailable = isinstance(exc, ProviderError) and (
                exc.category in {'timeout', 'network', 'dns', 'tls', 'http_error'} or
                (exc.http_status is not None and exc.http_status >= 500))
            state_update_failed = False
            try:
                with self.engine.begin() as connection:
                    connection.execute(text("UPDATE grp.auth_challenges SET state='UNCERTAIN' WHERE challenge_id=:id AND state='VERIFYING'"), {'id': challenge})
            except SQLAlchemyError as db_exc:
                _diagnostic(correlation, 'challenge_uncertain', 'database', sqlstate=_sqlstate(db_exc))
                state_update_failed = True
            try:
                self._failure(correlation, 'PROVIDER' if isinstance(exc, ProviderError) else 'INVALID')
            except IdentityFailure:
                state_update_failed = True
            raise IdentityFailure('unavailable' if provider_unavailable or state_update_failed else 'invalid',
                                  correlation_id=correlation) from None

    def register(self, challenge: uuid.UUID, profile: RegistrationRequest, otp: str) -> None:
        normalized, correlation = self._verify(challenge, 'REGISTER', profile.mobile, otp, profile)
        stage = 'registration_legacy_collision'
        try:
            with self.engine.begin() as connection:
                self._context(connection, correlation)
                # Treat common formatting and country-prefix variants as ambiguous.
                # A collision requires reconciliation; it never claims the old account.
                legacy = connection.execute(text('''SELECT 1 FROM grp.users
                    WHERE (phone IS NOT NULL AND (
                        regexp_replace(phone,'[^0-9]','','g')=:digits OR
                        (length(regexp_replace(phone,'[^0-9]','','g'))>=10 AND
                         right(regexp_replace(phone,'[^0-9]','','g'),10)=right(:digits,10))))
                       OR (CAST(:email AS text) IS NOT NULL AND lower(email)=lower(CAST(:email AS text))) LIMIT 1'''),
                    {'digits': normalized[1:], 'email': profile.email}).first()
                if legacy:
                    raise IdentityFailure('invalid')
                stage = 'registration_service_country'
                country = connection.execute(text('''SELECT 1 FROM grp.countries WHERE country_id=:id
                    AND is_active IS TRUE AND is_service_country IS TRUE'''), {'id': profile.country_id}).first()
                if not country:
                    raise IdentityFailure('invalid')
                stage = 'registration_create_user'
                user_id = connection.execute(text('''INSERT INTO grp.users(first_name,last_name,is_active,account_state,preferred_language,user_type)
                    VALUES (:first,:last,true,'PENDING',:language,'1') RETURNING user_id'''),
                    {'first': profile.first_name, 'last': profile.last_name, 'language': profile.language}).scalar_one()
                stage = 'registration_create_contacts'
                connection.execute(text('''INSERT INTO grp.user_contacts(user_id,channel,normalized_value,verified_at)
                    VALUES (:user,'SMS',:value,now())'''), {'user': user_id, 'value': normalized})
                if profile.email:
                    connection.execute(text("INSERT INTO grp.user_contacts(user_id,channel,normalized_value) VALUES (:user,'EMAIL',:value)"),
                                       {'user': user_id, 'value': profile.email})
                stage = 'registration_create_address'
                connection.execute(text('''INSERT INTO grp.user_addresses
                    (user_id,country_id,state_area_id,district_area_id,sub_district_area_id,local_body_area_id,city_area_id,address_line1,address_line2,postal_code)
                    VALUES (:user,:country_id,:state_area_id,:district_area_id,:sub_district_area_id,:local_body_area_id,:city_area_id,:address_line1,:address_line2,:postal_code)'''),
                    {'user': user_id, **profile.model_dump()})
                stage = 'registration_activate_user'
                connection.execute(text("UPDATE grp.users SET account_state='ACTIVE' WHERE user_id=:user"), {'user': user_id})
                stage = 'registration_consume_challenge'
                result = connection.execute(text("UPDATE grp.auth_challenges SET state='CONSUMED',consumed_at=now() WHERE challenge_id=:id AND state='VERIFYING'"), {'id': challenge})
                if result.rowcount != 1:
                    raise IdentityFailure('invalid')
        except (SQLAlchemyError, IdentityFailure) as exc:
            _diagnostic(correlation, stage, 'database' if isinstance(exc, SQLAlchemyError) else 'invalid',
                        sqlstate=_sqlstate(exc) if isinstance(exc, SQLAlchemyError) else None)
            self._failure(correlation, 'INVALID')
            raise IdentityFailure('invalid') from None

    def login(self, challenge: uuid.UUID, contact: str, otp: str) -> str:
        normalized, correlation = self._verify(challenge, 'LOGIN', contact, otp)
        token = new_session_token()
        stage = 'account_lookup'
        try:
            with self.engine.begin() as connection:
                user = connection.execute(text('''SELECT u.user_id,u.user_type FROM grp.users u JOIN grp.user_contacts c ON c.user_id=u.user_id
                    WHERE c.normalized_value=:contact AND c.retired_at IS NULL AND c.verified_at IS NOT NULL
                      AND u.account_state='ACTIVE' AND u.is_active IS TRUE
                      AND ((u.user_type='1' AND NOT EXISTS (SELECT 1 FROM grp.staff_profiles s WHERE s.user_id=u.user_id))
                        OR (u.user_type='2' AND EXISTS (SELECT 1 FROM grp.staff_profiles s WHERE s.user_id=u.user_id
                          AND s.employment_status='ACTIVE')
                          AND EXISTS (SELECT 1 FROM grp.user_contacts m WHERE m.user_id=u.user_id AND m.channel='SMS'
                            AND m.verified_at IS NOT NULL AND m.retired_at IS NULL)
                          AND EXISTS (SELECT 1 FROM grp.user_contacts e WHERE e.user_id=u.user_id AND e.channel='EMAIL'
                            AND e.verified_at IS NOT NULL AND e.retired_at IS NULL))
                        OR (u.user_type='3'
                          AND EXISTS (SELECT 1 FROM grp.user_contacts m WHERE m.user_id=u.user_id AND m.channel='SMS'
                            AND m.verified_at IS NOT NULL AND m.retired_at IS NULL)
                          AND EXISTS (SELECT 1 FROM grp.user_contacts e WHERE e.user_id=u.user_id AND e.channel='EMAIL'
                            AND e.verified_at IS NOT NULL AND e.retired_at IS NULL)))'''),
                    {'contact': normalized}).first()
                if user is None:
                    _diagnostic(correlation, 'login_commit', 'account_unavailable')
                    raise IdentityFailure('invalid')
                self._context(connection, correlation, user.user_id)
                if user.user_type == '3':
                    admin_access = connection.execute(text('''SELECT EXISTS (
                        SELECT 1 FROM grp_api.current_application_access()
                        WHERE role_code='ADMINISTRATOR' AND permission_code='ADMIN_DASHBOARD')''')).scalar_one()
                    if not admin_access:
                        _diagnostic(correlation, 'login_commit', 'account_unavailable')
                        raise IdentityFailure('invalid')
                stage = 'session_create'
                connection.execute(text('''INSERT INTO grp.auth_sessions(session_id,user_id,token_digest,expires_at)
                    VALUES (:id,:user,:digest,now()+interval '8 hours')'''),
                    {'id': uuid.uuid4(), 'user': user.user_id, 'digest': session_digest(token, self.session_key)})
                stage = 'challenge_consume'
                result = connection.execute(text("UPDATE grp.auth_challenges SET state='CONSUMED',consumed_at=now() WHERE challenge_id=:id AND state='VERIFYING'"), {'id': challenge})
                if result.rowcount != 1:
                    raise IdentityFailure('invalid')
            return token
        except SQLAlchemyError as exc:
            _diagnostic(correlation, stage, 'database', sqlstate=_sqlstate(exc))
            self._failure(correlation, 'INVALID')
            raise IdentityFailure('unavailable') from None
        except IdentityFailure:
            _diagnostic(correlation, 'login_commit', 'invalid')
            self._failure(correlation, 'INVALID')
            raise IdentityFailure('invalid') from None

    def principal(self, token: str) -> dict:
        """Return the minimal active session identity for citizen or verified staff."""
        try:
            digest = session_digest(token, self.session_key)
            with self.engine.begin() as connection:
                row = connection.execute(text('''SELECT u.user_id,u.user_type,u.preferred_language
                    FROM grp.auth_sessions s JOIN grp.users u ON u.user_id=s.user_id
                    WHERE s.token_digest=:digest AND s.revoked_at IS NULL AND s.expires_at>now()
                      AND u.account_state='ACTIVE' AND u.is_active IS TRUE
                      AND ((u.user_type='1' AND NOT EXISTS (SELECT 1 FROM grp.staff_profiles x WHERE x.user_id=u.user_id))
                        OR (u.user_type='2' AND EXISTS (SELECT 1 FROM grp.staff_profiles x WHERE x.user_id=u.user_id
                          AND x.employment_status='ACTIVE')
                          AND EXISTS (SELECT 1 FROM grp.user_contacts m WHERE m.user_id=u.user_id AND m.channel='SMS'
                            AND m.verified_at IS NOT NULL AND m.retired_at IS NULL)
                          AND EXISTS (SELECT 1 FROM grp.user_contacts e WHERE e.user_id=u.user_id AND e.channel='EMAIL'
                            AND e.verified_at IS NOT NULL AND e.retired_at IS NULL))
                        OR (u.user_type='3'
                          AND EXISTS (SELECT 1 FROM grp.user_contacts m WHERE m.user_id=u.user_id AND m.channel='SMS'
                            AND m.verified_at IS NOT NULL AND m.retired_at IS NULL)
                          AND EXISTS (SELECT 1 FROM grp.user_contacts e WHERE e.user_id=u.user_id AND e.channel='EMAIL'
                            AND e.verified_at IS NOT NULL AND e.retired_at IS NULL)))'''), {'digest': digest}).mappings().first()
                if row is None:
                    raise IdentityFailure('unauthorized')
                if row['user_type'] == '3':
                    self._context(connection, uuid.uuid4(), row['user_id'])
                    admin_access = connection.execute(text('''SELECT EXISTS (
                        SELECT 1 FROM grp_api.current_application_access()
                        WHERE role_code='ADMINISTRATOR' AND permission_code='ADMIN_DASHBOARD')''')).scalar_one()
                    if not admin_access:
                        raise IdentityFailure('unauthorized')
                return dict(row)
        except (ValueError, SQLAlchemyError):
            raise IdentityFailure('unauthorized') from None

    def profile(self, token: str) -> dict:
        try:
            digest = session_digest(token, self.session_key)
            with self.engine.connect() as connection:
                row = connection.execute(text('''SELECT u.user_id,u.first_name,u.last_name,u.preferred_language,
                    a.country_id,a.state_area_id,a.district_area_id,a.sub_district_area_id,a.local_body_area_id,a.city_area_id,
                    a.address_line1,a.address_line2,a.postal_code,c.normalized_value AS email,
                    (c.verified_at IS NOT NULL) AS email_verified
                    FROM grp.auth_sessions s JOIN grp.users u ON u.user_id=s.user_id
                    JOIN grp.user_addresses a ON a.user_id=u.user_id AND a.valid_to IS NULL
                    LEFT JOIN grp.user_contacts c ON c.user_id=u.user_id AND c.channel='EMAIL' AND c.retired_at IS NULL
                    WHERE s.token_digest=:digest AND s.revoked_at IS NULL AND s.expires_at>now()
                      AND u.account_state='ACTIVE' AND u.is_active IS TRUE AND u.user_type='1'
                      AND NOT EXISTS (SELECT 1 FROM grp.staff_profiles sp WHERE sp.user_id=u.user_id)'''), {'digest': digest}).mappings().first()
                if row is None:
                    raise IdentityFailure('unauthorized')
                return dict(row)
        except (ValueError, SQLAlchemyError):
            raise IdentityFailure('unauthorized') from None

    def logout(self, token: str) -> None:
        try:
            digest = session_digest(token, self.session_key)
            with self.engine.begin() as connection:
                row = connection.execute(text('SELECT user_id FROM grp.auth_sessions WHERE token_digest=:digest AND revoked_at IS NULL'), {'digest': digest}).first()
                if row:
                    self._context(connection, uuid.uuid4(), row.user_id)
                    connection.execute(text('UPDATE grp.auth_sessions SET revoked_at=now() WHERE token_digest=:digest AND revoked_at IS NULL'), {'digest': digest})
        except (ValueError, SQLAlchemyError):
            raise IdentityFailure('unavailable') from None

    def update_profile(self, token: str, profile: ProfileUpdate) -> None:
        try:
            digest = session_digest(token, self.session_key)
            with self.engine.begin() as connection:
                user = connection.execute(text('''SELECT u.user_id FROM grp.auth_sessions s
                    JOIN grp.users u ON u.user_id=s.user_id
                    WHERE s.token_digest=:digest AND s.revoked_at IS NULL AND s.expires_at>now()
                      AND u.account_state='ACTIVE' AND u.is_active IS TRUE AND u.user_type='1'
                      AND NOT EXISTS (SELECT 1 FROM grp.staff_profiles sp WHERE sp.user_id=u.user_id)
                    FOR UPDATE OF s'''), {'digest': digest}).first()
                if not user:
                    raise IdentityFailure('unauthorized')
                self._context(connection, uuid.uuid4(), user.user_id)
                params = {**profile.model_dump(), 'user': user.user_id}
                connection.execute(text('''UPDATE grp.users SET first_name=:first_name,last_name=:last_name,
                    preferred_language=:language WHERE user_id=:user'''), params)
                result = connection.execute(text('''UPDATE grp.user_addresses SET address_line1=:address_line1,
                    address_line2=:address_line2,postal_code=:postal_code
                    WHERE user_id=:user AND valid_to IS NULL'''), params)
                if result.rowcount != 1:
                    raise IdentityFailure('unavailable')
        except ValueError:
            raise IdentityFailure('unauthorized') from None
        except SQLAlchemyError:
            raise IdentityFailure('unavailable') from None

    def begin_email_verification(self, token: str, ip: str) -> uuid.UUID:
        try:
            with self.engine.connect() as connection:
                user_id = self._recent_user(connection, token)
                email = connection.execute(text('''SELECT normalized_value FROM grp.user_contacts
                    WHERE user_id=:user AND channel='EMAIL' AND verified_at IS NULL AND retired_at IS NULL'''),
                    {'user': user_id}).scalar_one_or_none()
                if not email:
                    raise IdentityFailure('invalid')
            return self.begin('LINK', email, ip, session_token=token)
        except ValueError:
            raise IdentityFailure('unauthorized') from None
        except SQLAlchemyError:
            raise IdentityFailure('unavailable') from None

    def verify_email(self, token: str, challenge: uuid.UUID, otp: str) -> None:
        try:
            with self.engine.connect() as connection:
                user_id = self._recent_user(connection, token)
                email = connection.execute(text('''SELECT normalized_value FROM grp.user_contacts
                    WHERE user_id=:user AND channel='EMAIL' AND verified_at IS NULL AND retired_at IS NULL'''),
                    {'user': user_id}).scalar_one_or_none()
            if not email:
                raise IdentityFailure('invalid')
            normalized, correlation = self._verify(challenge, 'LINK', email, otp, session_token=token)
            with self.engine.begin() as connection:
                user_id = self._recent_user(connection, token, lock=True)
                self._context(connection, correlation, user_id)
                result = connection.execute(text('''UPDATE grp.user_contacts SET verified_at=now()
                    WHERE user_id=:user AND channel='EMAIL' AND normalized_value=:email
                      AND verified_at IS NULL AND retired_at IS NULL'''), {'user': user_id, 'email': normalized})
                consumed = connection.execute(text('''UPDATE grp.auth_challenges SET state='CONSUMED',consumed_at=now()
                    WHERE challenge_id=:id AND user_id=:user AND state='VERIFYING' '''), {'id': challenge, 'user': user_id})
                if result.rowcount != 1 or consumed.rowcount != 1:
                    raise IdentityFailure('invalid')
        except ValueError:
            raise IdentityFailure('unauthorized') from None
        except SQLAlchemyError:
            raise IdentityFailure('unavailable') from None
