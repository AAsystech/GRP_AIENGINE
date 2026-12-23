"""Provider-independent contracts for asynchronous one-time-password providers."""

from typing import Protocol, runtime_checkable


class OTPProviderError(Exception):
    """A provider could not complete an OTP operation."""


class OTPHttpError(OTPProviderError):
    """The provider returned an HTTP failure."""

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


class OTPRejected(OTPProviderError):
    """The provider explicitly rejected an OTP operation."""

    def __init__(self, category: str = "provider_rejected", markers: tuple[str, ...] = ()):
        super().__init__("Identity provider rejected request")
        self.category = category
        self.markers = markers


class OTPUncertain(OTPProviderError):
    """Verification may have consumed the OTP without establishing identity."""


@runtime_checkable
class OTPProvider(Protocol):
    """Asynchronous interface implemented by OTP delivery providers."""

    provider_id: str

    @property
    def configured(self) -> bool:
        """Whether the provider has the settings required to make requests."""
        ...

    async def send(self, normalized_contact: str) -> str:
        """Send an OTP and return the provider's request reference."""
        ...

    async def retry(self, provider_reference: str, retry_channel: str | None = None) -> str:
        """Retry delivery and return the provider's request reference."""
        ...

    async def verify(self, provider_reference: str, otp: str, expected_contact: str) -> None:
        """Verify an OTP and bind success to the expected contact."""
        ...
