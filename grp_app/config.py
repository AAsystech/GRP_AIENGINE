"""Typed configuration for the consolidated backend runtime."""

import base64
import binascii
import re
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from grp_app.db.connection import validate_database_url


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    cors_allowed_origins: str = (
        "http://localhost:8081,http://127.0.0.1:8081,"
        "http://localhost:8082,http://127.0.0.1:8082,http://localhost:19006"
    )
    database_url: SecretStr
    otp_provider: Literal["msg91", "message_central"] = "msg91"
    msg91_auth_key: SecretStr = SecretStr("")
    msg91_widget_id: str = ""
    message_central_auth_token: SecretStr = SecretStr("")
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_reasoning_model: str = "openai/gpt-6-luna"
    openrouter_reasoning_provider: str = "openai"
    openrouter_stt_model: str = "openai/whisper-large-v3"
    identity_challenge_encryption_key: SecretStr
    identity_binding_hmac_key: SecretStr
    identity_session_hmac_key: SecretStr
    dev_employee_auto_login: bool = False

    @property
    def psycopg_database_url(self) -> str:
        return validate_database_url(self.database_url.get_secret_value())

    @model_validator(mode="after")
    def validate_security(self):
        self.psycopg_database_url
        decoded = []
        for key in (
            self.identity_challenge_encryption_key,
            self.identity_binding_hmac_key,
            self.identity_session_hmac_key,
        ):
            try:
                value = base64.b64decode(key.get_secret_value(), altchars=b"-_", validate=True)
            except (ValueError, binascii.Error):
                raise ValueError("Identity keys must be base64-encoded 32-byte values") from None
            if len(value) != 32:
                raise ValueError("Identity keys must be base64-encoded 32-byte values")
            decoded.append(value)
        if len(set(decoded)) != 3:
            raise ValueError("Identity keys must be distinct")
        if not self.openrouter_reasoning_model.strip() or not self.openrouter_stt_model.strip():
            raise ValueError("Model identifiers cannot be empty")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", self.openrouter_reasoning_provider):
            raise ValueError("Reasoning provider must be one provider slug")
        return self
