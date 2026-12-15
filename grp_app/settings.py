from pydantic_settings import BaseSettings, SettingsConfigDict


from pydantic import Field, SecretStr, model_validator
import base64
import binascii


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')

    database_url: str = 'postgresql+psycopg://grp_app:local@127.0.0.1:5433/grp_dev'
    app_env: str = 'development'
    mock_provider_mode: str = 'deterministic'
    cors_allowed_origins: str = 'http://localhost:8081,http://127.0.0.1:8081,http://localhost:8082,http://127.0.0.1:8082,http://localhost:19006'
    msg91_enabled: bool = False
    msg91_auth_key: SecretStr | None = None
    msg91_widget_id: str = ''
    openrouter_enabled: bool = False
    openrouter_api_key: SecretStr | None = None
    openrouter_allowed_providers: str = ''
    openrouter_base_url: str = 'https://openrouter.ai/api/v1'
    openrouter_reasoning_model: str = 'google/gemini-3.8-flash'
    openrouter_extraction_model: str = 'google/gemini-3.8-flash'
    openrouter_planning_model: str = 'google/gemini-3.8-flash'
    openrouter_vision_model: str = 'google/gemini-3.8-flash'
    openrouter_stt_model: str = 'openai/whisper-large-v3'
    openrouter_tts_model: str = 'elevenlabs/eleven-v4-turbo'
    openrouter_tts_voice_en: str = ''
    openrouter_tts_voice_te: str = ''
    openrouter_embedding_model: str = 'openai/text-embedding-3-small'
    # External processing of grievance text, audio, location or attachments
    # requires a separately recorded privacy approval. Credentials alone do
    # not enable this gate.
    openrouter_grievance_content_approved: bool = False
    openrouter_grievance_approval_reference: str = ''
    provider_timeout_seconds: float = Field(default=20, gt=0, le=120)
    identity_enabled: bool = False
    identity_challenge_encryption_key: SecretStr | None = None
    identity_binding_hmac_key: SecretStr | None = None
    identity_session_hmac_key: SecretStr | None = None

    @property
    def openrouter_synthetic_only(self) -> bool:
        """The LOCAL-SYNTHETIC-TEST reference is not citizen-data approval."""
        return (self.openrouter_enabled and self.openrouter_grievance_content_approved
                and self.openrouter_grievance_approval_reference.strip() == 'LOCAL-SYNTHETIC-TEST')

    @property
    def openrouter_external_grievance_allowed(self) -> bool:
        return (self.openrouter_enabled and bool(self.openrouter_api_key)
                and self.openrouter_grievance_content_approved
                and bool(self.openrouter_grievance_approval_reference.strip())
                and not self.openrouter_synthetic_only)

    @model_validator(mode='after')
    def validate_providers(self):
        if self.msg91_enabled and (not self.msg91_auth_key or not self.msg91_auth_key.get_secret_value().strip() or not self.msg91_widget_id.strip()):
            raise ValueError('Enabled MSG91 requires a server auth key and widget ID')
        if self.openrouter_enabled and (not self.openrouter_api_key or not self.openrouter_api_key.get_secret_value().strip()):
            raise ValueError('Enabled OpenRouter requires an API key')
        if self.openrouter_base_url.rstrip('/') != 'https://openrouter.ai/api/v1':
            raise ValueError('OpenRouter base URL must be the approved HTTPS endpoint')
        if self.openrouter_enabled and not all((self.openrouter_reasoning_model.strip(), self.openrouter_extraction_model.strip(), self.openrouter_planning_model.strip(), self.openrouter_vision_model.strip(), self.openrouter_stt_model.strip(), self.openrouter_tts_model.strip(), self.openrouter_embedding_model.strip())):
            raise ValueError('Enabled OpenRouter requires model identifiers')
        if self.openrouter_grievance_content_approved and not self.openrouter_grievance_approval_reference.strip():
            raise ValueError('Approved grievance processing requires an approval reference')
        if self.identity_enabled:
            if not self.msg91_enabled:
                raise ValueError('Identity requires MSG91 to be enabled')
            keys = []
            for value in (self.identity_challenge_encryption_key, self.identity_binding_hmac_key, self.identity_session_hmac_key):
                try:
                    decoded = base64.b64decode(value.get_secret_value(), altchars=b'-_', validate=True) if value else b''
                except (ValueError, binascii.Error):
                    raise ValueError('Identity keys must be base64-encoded 32-byte values') from None
                if len(decoded) != 32:
                    raise ValueError('Identity keys must be base64-encoded 32-byte values')
                keys.append(decoded)
            if len(set(keys)) != 3:
                raise ValueError('Identity keys must be distinct')
        return self


settings = Settings()
