import asyncio
import logging

import httpx
import pytest

from grp_app.providers.message_central import AsyncMessageCentral
from grp_app.providers.otp import (
    OTPHttpError,
    OTPProvider,
    OTPProviderError,
    OTPRejected,
    OTPUncertain,
)


def success_body(contact=None, verification_id="verify-123", status="VERIFICATION_COMPLETED"):
    data = {"verificationId": verification_id, "verificationStatus": status}
    if contact is not None:
        data["mobileNumber" if contact.startswith("+") else "email"] = contact
    return {"responseCode": 200, "message": "SUCCESS", "data": {**data, "responseCode": "200"}}


def run(handler, token="synthetic-token", otp_length=6):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return AsyncMessageCentral(client, token, otp_length)


def test_provider_conforms_and_missing_credentials_fail_closed():
    provider = run(lambda request: pytest.fail("network not allowed"), token="  ")
    assert isinstance(provider, OTPProvider)
    assert not provider.configured

    with pytest.raises(OTPProviderError):
        asyncio.run(provider.send("+919876543210"))


@pytest.mark.parametrize(
    ("contact", "expected_params"),
    [
        (
            "+919876543210",
            {"flowType": "SMS", "countryCode": "91", "mobileNumber": "9876543210"},
        ),
        (
            "+12025550123",
            {"flowType": "SMS", "countryCode": "1", "mobileNumber": "2025550123"},
        ),
        (
            "person@example.test",
            {"flowType": "EMAIL", "email": "person@example.test"},
        ),
    ],
)
def test_send_uses_documented_parameters_and_preserves_otp_length(contact, expected_params):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=success_body())

    provider = run(handler, otp_length=6)
    reference = asyncio.run(provider.send(contact))
    assert reference.startswith("mc1.")
    assert requests[0].method == "POST"
    assert requests[0].url.path == "/verification/v3/send"
    assert dict(requests[0].url.params) == {**expected_params, "otpLength": "6"}
    assert requests[0].headers["authToken"] == "synthetic-token"


def test_send_rejects_business_failure_and_missing_verification_id():
    def rejected(request):
        return httpx.Response(
            200, json={"responseCode": 702, "message": "WRONG_OTP_PROVIDED", "data": {}}
        )

    with pytest.raises(OTPRejected):
        asyncio.run(run(rejected).send("person@example.test"))

    with pytest.raises(OTPProviderError):
        asyncio.run(
            run(lambda request: httpx.Response(200, json=success_body() | {"data": {}})).send(
                "person@example.test"
            )
        )


def test_successful_verification_sends_id_and_code_and_binds_contact():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=success_body())

    provider = run(handler)
    reference = asyncio.run(provider.send("+919876543210"))
    asyncio.run(provider.verify(reference, "123456", "+919876543210"))
    assert requests[1].method == "GET"
    assert requests[1].url.path == "/verification/v3/validateOtp"
    assert dict(requests[1].url.params) == {"verificationId": "verify-123", "code": "123456"}


@pytest.mark.parametrize("code", [702, 705])
def test_wrong_and_expired_otp_are_explicit_rejections(code):
    def handler(request):
        if request.url.path.endswith("/send"):
            return httpx.Response(200, json=success_body())
        return httpx.Response(
            200, json={"responseCode": code, "message": "OTP_REJECTED", "data": {}}
        )

    provider = run(handler)
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPRejected):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))


@pytest.mark.parametrize(("status", "category"), [(401, "authentication"), (429, "rate_limit")])
def test_authentication_failure_and_rate_limit_are_http_errors(status, category):
    provider = run(lambda request: httpx.Response(status, text="private response"))
    with pytest.raises(OTPHttpError) as failure:
        asyncio.run(provider.send("person@example.test"))
    assert failure.value.http_status == status
    assert failure.value.category == category
    assert "private" not in str(failure.value)


@pytest.mark.parametrize("response", [b"not-json", b"x" * 16_385])
def test_malformed_or_oversized_send_response_fails_sanitized(response):
    provider = run(lambda request: httpx.Response(200, content=response))
    with pytest.raises(OTPProviderError) as failure:
        asyncio.run(provider.send("person@example.test"))
    assert "not-json" not in str(failure.value)


def test_network_timeout_is_sanitized_and_verification_is_uncertain():
    def timeout_handler(request):
        raise httpx.ReadTimeout("private-contact private-token", request=request)

    provider = run(timeout_handler)
    with pytest.raises(OTPProviderError) as failure:
        asyncio.run(provider.send("person@example.test"))
    assert "private" not in str(failure.value)

    def verification_timeout(request):
        if request.url.path.endswith("/send"):
            return httpx.Response(200, json=success_body())
        raise httpx.ReadTimeout("private-contact private-token", request=request)

    provider = run(verification_timeout)
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPUncertain):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))


def test_noncompleted_status_and_mismatched_contact_or_verification_id_fail():
    provider = run(lambda request: httpx.Response(200, json=success_body(status="PENDING")))
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPUncertain):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))

    provider = run(lambda request: httpx.Response(200, json=success_body("other@example.test")))
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPRejected):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))

    def mismatched_id(request):
        if request.url.path.endswith("/send"):
            return httpx.Response(200, json=success_body())
        return httpx.Response(
            200, json=success_body("person@example.test", verification_id="different")
        )

    provider = run(mismatched_id)
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPRejected):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))


def test_reference_contact_mismatch_and_unsupported_retry():
    provider = run(lambda request: httpx.Response(200, json=success_body()))
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPRejected):
        asyncio.run(provider.verify(reference, "123456", "other@example.test"))
    with pytest.raises(OTPProviderError, match="unsupported"):
        asyncio.run(provider.retry(reference))


def test_http_client_debug_logs_redact_sensitive_query_values(caplog):
    caplog.set_level(logging.DEBUG, logger="httpx")
    caplog.set_level(logging.DEBUG, logger="httpcore")
    caplog.set_level(logging.DEBUG, logger="message-central-test")

    def handler(request):
        return httpx.Response(200, json=success_body())

    provider = run(handler)
    reference = asyncio.run(provider.send("person@example.test"))
    asyncio.run(provider.verify(reference, "987654", "person@example.test"))
    logging.getLogger("httpx").debug("authToken=synthetic-token?code=987654&contact=person@example.test")
    for secret in ("person@example.test", "987654", "verify-123", "synthetic-token"):
        assert secret not in caplog.text
