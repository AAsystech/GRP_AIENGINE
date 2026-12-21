import base64

import pytest
from pydantic import ValidationError

from grp_app.config import AppConfig


def key(value):
    return base64.b64encode(bytes([value]) * 32).decode()


def config(**overrides):
    values = {
        "database_url": "postgresql://grp_app:test@127.0.0.1:55435/grp_dev",
        "identity_challenge_encryption_key": key(1),
        "identity_binding_hmac_key": key(2),
        "identity_session_hmac_key": key(3),
    }
    return AppConfig(_env_file=None, **(values | overrides))


def test_defaults_and_secret_representation():
    settings = config()
    assert not settings.dev_employee_auto_login
    assert settings.openrouter_reasoning_model == "openai/gpt-6-luna"
    assert settings.openrouter_reasoning_provider == "openai"
    assert settings.openrouter_stt_model == "openai/whisper-large-v3"
    assert key(1) not in repr(settings)


def test_retired_provider_switches_do_not_change_active_configuration(monkeypatch):
    for name in (
        "OPENROUTER_ENABLED",
        "MSG91_ENABLED",
        "IDENTITY_ENABLED",
        "OPENROUTER_GRIEVANCE_CONTENT_APPROVED",
        "OPENROUTER_BASE_URL",
    ):
        monkeypatch.setenv(
            name, "https://untrusted.example/api/v1" if name.endswith("BASE_URL") else "true"
        )
    settings = config()
    assert not hasattr(settings, "openrouter_base_url")
    assert not hasattr(settings, "openrouter_grievance_content_approved")
    assert not hasattr(settings, "openrouter_enabled")
    assert not hasattr(settings, "msg91_enabled")
    assert not hasattr(settings, "identity_enabled")


@pytest.mark.parametrize(
    "missing",
    ["identity_challenge_encryption_key", "identity_binding_hmac_key", "identity_session_hmac_key"],
)
def test_identity_configuration_requires_all_keys(missing, monkeypatch):
    monkeypatch.delenv(missing.upper(), raising=False)
    values = {
        "database_url": "postgresql://grp_app:test@127.0.0.1:55435/grp_dev",
        "identity_challenge_encryption_key": key(1),
        "identity_binding_hmac_key": key(2),
        "identity_session_hmac_key": key(3),
    }
    del values[missing]
    with pytest.raises(ValidationError):
        AppConfig(_env_file=None, **values)


@pytest.mark.parametrize("value", ["bad", key(1)])
def test_invalid_or_reused_keys_are_rejected(value):
    with pytest.raises(ValidationError):
        config(identity_binding_hmac_key=value)


@pytest.mark.parametrize("provider", ["", "openai,google", "openai/other", "UPPER", " openai"])
def test_reasoning_provider_must_be_one_valid_slug(provider):
    with pytest.raises(ValidationError):
        config(openrouter_reasoning_provider=provider)


@pytest.mark.parametrize("size", [0, 1, 31, 33, 64])
def test_identity_keys_require_exactly_32_decoded_bytes(size):
    encoded = base64.urlsafe_b64encode(b"x" * size).decode("ascii")
    for field in (
        "identity_challenge_encryption_key",
        "identity_binding_hmac_key",
        "identity_session_hmac_key",
    ):
        with pytest.raises(ValidationError):
            config(**{field: encoded})


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("identity_challenge_encryption_key", "identity_binding_hmac_key"),
        ("identity_challenge_encryption_key", "identity_session_hmac_key"),
        ("identity_binding_hmac_key", "identity_session_hmac_key"),
    ],
)
def test_every_pair_of_identity_keys_must_be_distinct(left, right):
    with pytest.raises(ValidationError):
        config(**{left: key(7), right: key(7)})
