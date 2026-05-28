from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Task Variant Generator"
    app_env: str = "local"
    database_path: str = "./app.db"

    llm_provider: str = "mock"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "mock-model"
    llm_verify_ssl_certs: bool = True  # Set to False for GigaChat with self-signed certs

    # GigaChat-specific settings
    llm_gigachat_scope: str = "GIGACHAT_API_PERS"
    llm_gigachat_auth_url: str = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()