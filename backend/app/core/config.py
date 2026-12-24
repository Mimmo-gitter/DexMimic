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
    app_version: str = "0.4.0"

    cors_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"
    )

    database_url: str = "postgresql+asyncpg://dexmimic:dexmimic_dev_pass@127.0.0.1:5433/dexmimic"
    test_database_url: str = (
        "postgresql+asyncpg://dexmimic:dexmimic_dev_pass@127.0.0.1:5433/dexmimic_test"
    )

    jwt_secret_key: str = "dexmimic-dev-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 120

    replay_error_tolerance_deg: float = 10.0

    model_artifacts_dir: str = "storage/models"
    ota_firmware_dir: str = "storage/firmware"
    backups_dir: str = "storage/backups"
    certificates_dir: str = "storage/certs"

    default_locale: str = "uk-UA"
    default_timezone: str = "Europe/Kyiv"
    default_unit_system: str = "metric"
    gdpr_policy_version: str = "1.0"

    llm_api_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model_name: str = "gpt-4o-mini"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
