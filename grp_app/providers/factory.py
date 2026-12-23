"""Construction of the configured OTP provider."""

from httpx import AsyncClient

from grp_app.config import AppConfig
from grp_app.providers.message_central import AsyncMessageCentral
from grp_app.providers.msg91 import AsyncMsg91
from grp_app.providers.otp import OTPProvider


def create_otp_provider(client: AsyncClient, config: AppConfig) -> OTPProvider:
    """Construct only the selected provider without making network requests."""
    if config.otp_provider == "msg91":
        return AsyncMsg91(
            client,
            config.msg91_auth_key.get_secret_value(),
            config.msg91_widget_id,
        )
    if config.otp_provider == "message_central":
        return AsyncMessageCentral(client, config.message_central_auth_token.get_secret_value())
    raise ValueError("Unsupported OTP provider")
