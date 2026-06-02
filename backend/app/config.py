from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve backend/ directory relative to this file (backend/app/config.py)
_BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "Task Variant Generator"
    app_env: str = "local"
    database_path: str = str(_BACKEND_DIR / "app.db")

    llm_provider: str = "mock"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "mock-model"
    llm_verify_ssl_certs: bool = True

    # GigaChat-specific settings
    llm_gigachat_scope: str = "GIGACHAT_API_PERS"
    llm_gigachat_auth_url: str = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"

    # Auth / JWT
    jwt_secret: str = "hackathon-dev-secret-change-in-production"

    # Token limits
    daily_token_limit: int = 20000

    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
