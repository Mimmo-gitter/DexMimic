from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DexMimic REST API"
    app_version: str = "0.2.0"

    database_url: str = "postgresql+asyncpg://dexmimic:dexmimic_dev_pass@127.0.0.1:5433/dexmimic"
    test_database_url: str = (
        "postgresql+asyncpg://dexmimic:dexmimic_dev_pass@127.0.0.1:5433/dexmimic_test"
    )

    jwt_secret_key: str = "dexmimic-dev-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 120

    replay_error_tolerance_deg: float = 10.0


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
