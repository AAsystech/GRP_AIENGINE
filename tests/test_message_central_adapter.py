import asyncio
import logging

import httpx
import pytest

from grp_app.providers.message_central import AsyncMessageCentral
from grp_app.providers.message_central import SensitiveHttpLogFilter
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
        if contact.startswith("+"):
            data["mobileNumber"] = contact
            data["countryCode"] = "91" if contact.startswith("+91") else "1"
        else:
            data["email"] = contact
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
def test_documented_wrong_and_expired_otp_codes_are_explicit_rejections(code):
    def handler(request):
        if request.url.path.endswith("/send"):
            return httpx.Response(200, json=success_body())
        return httpx.Response(200, json={
            "responseCode": code,
            "message": "WRONG_OTP_PROVIDED" if code == 702 else "VERIFICATION_EXPIRED",
            "data": {"responseCode": str(code)},
        })

    provider = run(handler)
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPRejected):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))


@pytest.mark.parametrize("code", [700, 701, 703, 704, 800, 999])
def test_unknown_or_ambiguous_verification_codes_are_uncertain(code):
    def handler(request):
        if request.url.path.endswith("/send"):
            return httpx.Response(200, json=success_body())
        return httpx.Response(
            200,
            json={"responseCode": code, "message": "FAILURE", "data": {"responseCode": str(code)}},
        )

    provider = run(handler)
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPUncertain):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))


@pytest.mark.parametrize(
    "body",
    [
        {"responseCode": 200, "message": "SUCCESS", "data": {"responseCode": "702"}},
        {
            "responseCode": 200,
            "message": "SUCCESS",
            "data": {
                "responseCode": "200",
                "verificationStatus": "VERIFICATION_COMPLETED",
                "errorMessage": "verification mismatch",
            },
        },
    ],
)
def test_inconsistent_or_error_bearing_success_responses_are_uncertain(body):
    def handler(request):
        if request.url.path.endswith("/send"):
            return httpx.Response(200, json=success_body())
        return httpx.Response(200, json=body)

    provider = run(handler)
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPUncertain):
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
    with pytest.raises(OTPUncertain):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))

    def mismatched_id(request):
        if request.url.path.endswith("/send"):
            return httpx.Response(200, json=success_body())
        return httpx.Response(
            200, json=success_body("person@example.test", verification_id="different")
        )

    provider = run(mismatched_id)
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPUncertain):
        asyncio.run(provider.verify(reference, "123456", "person@example.test"))


def test_reference_contact_mismatch_and_unsupported_retry():
    provider = run(lambda request: httpx.Response(200, json=success_body()))
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPRejected):
        asyncio.run(provider.verify(reference, "123456", "other@example.test"))
    with pytest.raises(OTPProviderError, match="unsupported"):
        asyncio.run(provider.retry(reference))


@pytest.mark.parametrize(
    ("expected", "country_code", "returned"),
    [
        ("+919876543210", "91", "9876543210"),
        ("+919876543210", "91", "919876543210"),
        ("+919876543210", "91", "+919876543210"),
        ("+12025550123", "1", "2025550123"),
        ("+12025550123", "1", "12025550123"),
        ("+12025550123", "1", "+12025550123"),
    ],
)
def test_documented_mobile_representations_normalize_to_bound_contact(
    expected, country_code, returned
):
    def handler(request):
        if request.url.path.endswith("/send"):
            return httpx.Response(200, json=success_body())
        data = {
            "responseCode": "200",
            "verificationId": "verify-123",
            "verificationStatus": "VERIFICATION_COMPLETED",
            "errorMessage": None,
            "countryCode": country_code,
            "mobileNumber": returned,
        }
        return httpx.Response(
            200, json={"responseCode": 200, "message": "SUCCESS", "data": data}
        )

    provider = run(handler)
    reference = asyncio.run(provider.send(expected))
    asyncio.run(provider.verify(reference, "123456", expected))


def test_email_return_contact_uses_application_normalization():
    provider = run(
        lambda request: httpx.Response(
            200,
            json=success_body("Alice@EXAMPLE.TEST")
            if request.url.path.endswith("/validateOtp")
            else success_body(),
        )
    )
    reference = asyncio.run(provider.send("Alice@EXAMPLE.TEST"))
    asyncio.run(provider.verify(reference, "123456", "Alice@example.test"))


def test_genuinely_different_mobile_and_wrong_country_are_uncertain():
    for returned, country in (("2025550199", "1"), ("2025550123", "91")):

        def handler(request):
            if request.url.path.endswith("/send"):
                return httpx.Response(200, json=success_body())
            return httpx.Response(
                200,
                json={
                    "responseCode": 200,
                    "message": "SUCCESS",
                    "data": {
                        "responseCode": "200",
                        "verificationId": "verify-123",
                        "verificationStatus": "VERIFICATION_COMPLETED",
                        "errorMessage": None,
                        "countryCode": country,
                        "mobileNumber": returned,
                    },
                },
            )

        provider = run(handler)
        reference = asyncio.run(provider.send("+12025550123"))
        with pytest.raises(OTPUncertain):
            asyncio.run(provider.verify(reference, "123456", "+12025550123"))


def test_verification_requires_configured_otp_length():
    provider = run(lambda request: httpx.Response(200, json=success_body()), otp_length=4)
    reference = asyncio.run(provider.send("person@example.test"))
    with pytest.raises(OTPRejected):
        asyncio.run(provider.verify(reference, "12345", "person@example.test"))
    with pytest.raises(ValueError):
        run(lambda request: httpx.Response(200), otp_length=9)


def test_httpx_and_httpcore_descendant_logs_redact_urls_and_header_representations(caplog):
    caplog.set_level(logging.DEBUG, logger="httpx")
    caplog.set_level(logging.DEBUG, logger="httpcore")
    caplog.handler.addFilter(SensitiveHttpLogFilter())

    logging.getLogger("httpx._client").debug(
        "request=%r", "<Request GET https://example.test/validate?verificationId=verify-123&code=987654&email=person@example.test>"
    )
    logging.getLogger("httpcore.http11").debug(
        "headers=%r",
        "Headers({b'authToken': b'synthetic-token', b'X-OTP': b'987654', "
        "b'X-Contact': b'person@example.test', b'X-VerificationId': b'verify-123'})",
    )
    for secret in ("person@example.test", "987654", "verify-123", "synthetic-token"):
        assert secret not in caplog.text


def test_importing_provider_does_not_install_global_logger_filters():
    assert not any(
        isinstance(item, SensitiveHttpLogFilter)
        for name in ("httpx", "httpcore", "httpx._client", "httpcore.http11")
        for item in logging.getLogger(name).filters
    )
