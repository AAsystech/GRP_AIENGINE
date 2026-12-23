from grp_app.providers.otp import (
    OTPHttpError,
    OTPProvider,
    OTPProviderError,
    OTPRejected,
    OTPUncertain,
)


class StubOTPProvider:
    provider_id = "stub"
    configured = True

    async def send(self, normalized_contact: str) -> str:
        return "request-reference"

    async def retry(self, provider_reference: str, retry_channel: str | None = None) -> str:
        return "retry-reference"

    async def verify(self, provider_reference: str, otp: str, expected_contact: str) -> None:
        return None


def test_otp_provider_contract_is_structural():
    assert isinstance(StubOTPProvider(), OTPProvider)


def test_otp_provider_errors_preserve_failure_distinctions():
    http_error = OTPHttpError(429)
    rejected = OTPRejected("otp_rejected", ("otp",))

    assert isinstance(http_error, OTPProviderError)
    assert http_error.http_status == 429
    assert http_error.category == "rate_limit"
    assert isinstance(rejected, OTPProviderError)
    assert rejected.category == "otp_rejected"
    assert rejected.markers == ("otp",)
    assert isinstance(OTPUncertain(), OTPProviderError)
