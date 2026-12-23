import base64
import logging

import httpx
import pytest

from grp_app.config import AppConfig
from grp_app.providers.factory import create_otp_provider
from grp_app.providers.message_central import (
    AsyncMessageCentral,
    SensitiveHttpLogFilter,
    configure_sensitive_http_logging,
)
from grp_app.providers.msg91 import AsyncMsg91
from grp_app.providers.otp import OTPProvider


def key(value):
    return base64.b64encode(bytes([value]) * 32).decode()


def settings(**overrides):
    values = {
        "database_url": "postgresql://grp_app:test@127.0.0.1:55435/grp_dev",
        "identity_challenge_encryption_key": key(1),
        "identity_binding_hmac_key": key(2),
        "identity_session_hmac_key": key(3),
    }
    return AppConfig(_env_file=None, **(values | overrides))


@pytest.mark.parametrize(
    ("overrides", "expected_type", "expected_id", "configured"),
    [
        ({}, AsyncMsg91, "msg91", False),
        ({"otp_provider": "msg91", "msg91_auth_key": "key", "msg91_widget_id": "widget"}, AsyncMsg91, "msg91", True),
        ({"otp_provider": "message_central", "message_central_auth_token": "token"}, AsyncMessageCentral, "message_central", True),
    ],
)
def test_factory_constructs_only_selected_provider_without_network(
    overrides, expected_type, expected_id, configured
):
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: pytest.fail("factory must not make requests"))
    )
    provider = create_otp_provider(client, settings(**overrides))
    assert isinstance(provider, expected_type)
    assert isinstance(provider, OTPProvider)
    assert provider.provider_id == expected_id
    assert provider.configured is configured
    assert provider._client is client


def test_inactive_provider_credentials_are_not_required_and_no_fallback_occurs():
    message_central = create_otp_provider(
        httpx.AsyncClient(transport=httpx.MockTransport(lambda request: pytest.fail("network"))),
        settings(otp_provider="message_central", message_central_auth_token="token"),
    )
    assert isinstance(message_central, AsyncMessageCentral)
    assert message_central.configured

    unconfigured_message_central = create_otp_provider(
        httpx.AsyncClient(transport=httpx.MockTransport(lambda request: pytest.fail("network"))),
        settings(otp_provider="message_central"),
    )
    assert isinstance(unconfigured_message_central, AsyncMessageCentral)
    assert not unconfigured_message_central.configured


def test_startup_logging_protection_covers_descendants_and_keeps_app_diagnostics(caplog):
    transport_loggers = [logging.getLogger(name) for name in ("httpx", "httpcore")]
    transport_loggers.extend(
        logger
        for name, logger in logging.Logger.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
        and (name.startswith("httpx.") or name.startswith("httpcore."))
        and logger not in transport_loggers
    )
    previous_levels = [logger.level for logger in transport_loggers]
    previous_filters = [list(logger.filters) for logger in transport_loggers]
    handlers = {*logging.getLogger().handlers, logging.lastResort}
    handler_filters = [(handler, list(handler.filters)) for handler in handlers]
    caplog.set_level(logging.DEBUG)
    try:
        configure_sensitive_http_logging()
        assert all(logger.getEffectiveLevel() >= logging.WARNING for logger in transport_loggers)
        assert any(
            isinstance(item, SensitiveHttpLogFilter) for item in caplog.handler.filters
        )

        logging.getLogger("httpx._client").debug("url=https://host.invalid?code=654321")
        logging.getLogger("httpcore.http11").warning(
            "Headers({'authToken': 'secret-token', 'X-Contact': 'person@example.test', "
            "'X-OTP': '654321', 'X-VerificationId': 'verify-secret'})"
        )
        logging.getLogger("uvicorn.error").warning("identity_provider category=unavailable")
        assert "secret-token" not in caplog.text
        assert "person@example.test" not in caplog.text
        assert "654321" not in caplog.text
        assert "verify-secret" not in caplog.text
        assert "identity_provider category=unavailable" in caplog.text
    finally:
        for logger, level, filters in zip(transport_loggers, previous_levels, previous_filters):
            logger.setLevel(level)
            logger.filters[:] = filters
        for handler, filters in handler_filters:
            handler.filters[:] = filters
        caplog.handler.filters[:] = [
            item for item in caplog.handler.filters if not isinstance(item, SensitiveHttpLogFilter)
        ]
