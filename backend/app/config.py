from __future__ import annotations

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database — defaults to local SQLite so the server starts without Postgres
    DATABASE_URL: str = "sqlite+aiosqlite:///./regency.db"

    # Redis — optional; features that need it (OTP cache, rate limiting) degrade
    # gracefully when not available.  Set to empty string to disable.
    REDIS_URL: str = ""

    # Meilisearch
    MEILISEARCH_URL: str = "http://localhost:7700"
    MEILISEARCH_KEY: str = "regency_meili_dev"

    # Auth — JWT_SECRET required and must be ≥ 32 chars
    JWT_SECRET: str = "dev_secret_change_this_in_production_abcdef1234567890"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    # AI — optional; absence activates demo mode
    ANTHROPIC_API_KEY: str = ""

    # App
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "http://localhost:3000"
    EMERGENCY_PHONE: str = "9228052805"

    @model_validator(mode="after")
    def _validate_secrets(self) -> Settings:
        if len(self.JWT_SECRET) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return self

    @property
    def ai_mode(self) -> str:
        return "live" if self.ANTHROPIC_API_KEY else "demo"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    @property
    def redis_enabled(self) -> bool:
        return bool(self.REDIS_URL)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
