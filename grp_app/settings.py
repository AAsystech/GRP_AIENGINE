from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')

    database_url: str = 'postgresql+psycopg://grp_app:local@127.0.0.1:5433/grp_dev'
    app_env: str = 'development'
    mock_provider_mode: str = 'deterministic'
    cors_allowed_origins: str = 'http://localhost:8081,http://127.0.0.1:8081,http://localhost:8082,http://127.0.0.1:8082,http://localhost:19006'


settings = Settings()
