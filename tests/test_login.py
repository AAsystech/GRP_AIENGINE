import asyncio
import base64
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from grp_app.auth.login import InvalidLogin, LoginService, normalize_contact
from grp_app.auth.registration import RegistrationService
from grp_app.challenge_crypto import encrypt_request_id
from grp_app.identity_contracts import RegistrationRequest
from grp_app.providers.msg91 import AsyncMsg91, Msg91Error
from grp_app.providers.otp import OTPUncertain


@pytest.mark.parametrize("contact", ["", "  "])
def test_empty_contact_is_rejected_before_provider_use(contact):
    with pytest.raises(InvalidLogin):
        normalize_contact(contact)




def test_msg91_checks_business_status_and_verified_identifier():
    async def exercise():
        calls = []

        def handler(request):
            calls.append(request.url.path)
            if request.url.path.endswith("sendOtp"):
                return httpx.Response(200, json={"type": "success", "message": "reference"})
            if request.url.path.endswith("verifyOtp"):
                return httpx.Response(200, json={"type": "success", "message": "temporary-token"})
            return httpx.Response(200, json={"type": "success", "message": "10000000000"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = AsyncMsg91(client, "synthetic-key", "synthetic-widget")
            assert await provider.send("+10000000000") == "reference"
            await provider.verify("reference", "123456", "+10000000000")
            with pytest.raises(Msg91Error):
                await provider.verify("reference", "123456", "+10000000001")
        assert calls[:3] == [
            "/api/v5/widget/sendOtp",
            "/api/v5/widget/verifyOtp",
            "/api/v5/widget/verifyAccessToken",
        ]

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json={"type": "error", "message": "private provider detail"}
                )
            )
        ) as client:
            with pytest.raises(Msg91Error) as error:
                await AsyncMsg91(client, "synthetic-key", "synthetic-widget").send("+10000000000")
            assert "private provider detail" not in str(error.value)

    asyncio.run(exercise())


class _ChallengeConnection:
    @asynccontextmanager
    async def transaction(self):
        yield


class _ChallengePool:
    def __init__(self):
        self.conn = _ChallengeConnection()

    @asynccontextmanager
    async def connection(self):
        yield self.conn


class _CountingProvider:
    def __init__(self, provider_id):
        self.provider_id = provider_id
        self.configured = True
        self.verify_calls = []

    async def send(self, contact):
        return "new-reference"

    async def retry(self, provider_reference, retry_channel=None):
        return provider_reference

    async def verify(self, provider_reference, otp, expected_contact):
        self.verify_calls.append((provider_reference, otp, expected_contact))


def _login_config():
    return SimpleNamespace(
        identity_binding_hmac_key=SecretStr(base64.b64encode(b"b" * 32).decode()),
        identity_challenge_encryption_key=SecretStr(base64.b64encode(b"e" * 32).decode()),
        identity_session_hmac_key=SecretStr(base64.b64encode(b"s" * 32).decode()),
    )


@pytest.mark.parametrize(
    ("issuing_provider", "active_provider"),
    [("msg91", "message_central"), ("message_central", "msg91")],
)
def test_provider_switch_rejects_login_challenge_without_calling_provider(
    monkeypatch, issuing_provider, active_provider
):
    from grp_app.auth import login as login_module

    provider = _CountingProvider(active_provider)
    service = LoginService(_ChallengePool(), provider, _login_config())
    challenge_id = uuid4()
    contact = "+12025550123"
    user_id = 41
    tagged_reference = f"grp-otp-v1:{issuing_provider}:issued-reference"
    protected = encrypt_request_id(
        service.encryption_key, challenge_id, "LOGIN", tagged_reference
    )
    challenge = {
        "user_id": user_id,
        "contact_digest": service._digest("contact", contact),
        "binding_digest": service._binding(challenge_id, contact, user_id),
        "provider_reference": base64.b64encode(protected).decode("ascii"),
    }
    released = []
    monkeypatch.setattr(login_module.challenges, "claim_verification", lambda *args: _async_value(challenge))
    monkeypatch.setattr(
        login_module.challenges,
        "release_verification",
        lambda *args, **kwargs: _async_value(released.append(kwargs["uncertain"])),
    )
    monkeypatch.setattr(
        login_module.challenges,
        "audit_failed_verification",
        lambda *args, **kwargs: _async_value(None),
    )

    with pytest.raises(InvalidLogin):
        asyncio.run(service.verify(challenge_id, contact, "123456"))
    assert provider.verify_calls == []
    assert released == [True]


async def _async_value(value):
    return value


def test_provider_reference_tags_and_legacy_msg91_compatibility():
    msg91 = LoginService(_ChallengePool(), _CountingProvider("msg91"), _login_config())
    central = LoginService(
        _ChallengePool(), _CountingProvider("message_central"), _login_config()
    )
    assert msg91._protect_provider_reference("old-style") == "grp-otp-v1:msg91:old-style"
    assert msg91._provider_reference_for_active_provider("legacy-untagged-reference") == (
        "legacy-untagged-reference"
    )
    with pytest.raises(OTPUncertain):
        central._provider_reference_for_active_provider("legacy-untagged-reference")
    tagged = central._protect_provider_reference("mc1-reference")
    assert central._provider_reference_for_active_provider(tagged) == "mc1-reference"
    with pytest.raises(OTPUncertain):
        msg91._provider_reference_for_active_provider(tagged)


def _registration_profile():
    return RegistrationRequest(
        first_name="Citizen",
        last_name="Example",
        mobile="+12025550123",
        country_id=1,
        state_area_id=2,
        district_area_id=3,
        sub_district_area_id=4,
        local_body_area_id=5,
        address_line1="One Example Way",
        postal_code="10001",
    )


def _mock_failed_challenge_audit(monkeypatch, module, challenge, released):
    monkeypatch.setattr(
        module.challenges,
        "claim_verification",
        lambda *args, **kwargs: _async_value(challenge),
    )
    monkeypatch.setattr(
        module.challenges,
        "release_verification",
        lambda *args, **kwargs: _async_value(released.append(kwargs["uncertain"])),
    )
    monkeypatch.setattr(
        module.challenges,
        "audit_failed_verification",
        lambda *args, **kwargs: _async_value(None),
    )


def test_provider_switch_rejects_registration_challenge_without_provider_call(monkeypatch):
    from grp_app.auth import registration as registration_module

    provider = _CountingProvider("message_central")
    service = RegistrationService(_ChallengePool(), provider, _login_config())
    challenge_id = uuid4()
    profile = _registration_profile()
    tagged_reference = "grp-otp-v1:msg91:issued-reference"
    protected = encrypt_request_id(
        service.encryption_key, challenge_id, "REGISTER", tagged_reference
    )
    challenge = {
        "user_id": None,
        "contact_digest": service._digest("contact", profile.mobile),
        "binding_digest": service._registration_binding(challenge_id, profile),
        "provider_reference": base64.b64encode(protected).decode("ascii"),
    }
    released = []
    _mock_failed_challenge_audit(monkeypatch, registration_module, challenge, released)

    with pytest.raises(InvalidLogin):
        asyncio.run(service.complete_registration(challenge_id, profile, "123456"))
    assert provider.verify_calls == []
    assert released == [True]


def test_provider_switch_rejects_email_challenge_without_provider_call(monkeypatch):
    from grp_app.auth import login as login_module

    provider = _CountingProvider("message_central")
    service = LoginService(_ChallengePool(), provider, _login_config())
    user_id = 41
    session = b"session-digest"
    challenge_id = uuid4()
    email = "Citizen@EXAMPLE.TEST"
    normalized_email = normalize_contact(email)
    tagged_reference = "grp-otp-v1:msg91:issued-reference"
    protected = encrypt_request_id(service.encryption_key, challenge_id, "LINK", tagged_reference)
    challenge = {
        "user_id": user_id,
        "contact_digest": service._digest("contact", normalized_email),
        "binding_digest": service._email_binding(
            challenge_id, user_id, normalized_email, session
        ),
        "provider_reference": base64.b64encode(protected).decode("ascii"),
    }
    released = []
    _mock_failed_challenge_audit(monkeypatch, login_module, challenge, released)
    monkeypatch.setattr(
        login_module.challenges, "current_email", lambda *args, **kwargs: _async_value(email)
    )
    async def current_citizen(conn, current_user_id, current_session):
        return None

    service._current_citizen = current_citizen
    with pytest.raises(InvalidLogin):
        asyncio.run(service.verify_email(user_id, session, challenge_id, "123456"))
    assert provider.verify_calls == []
    assert released == [True]






