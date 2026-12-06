"""Application configuration loaded strictly from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "VoxGuard AI"
    APP_VERSION: str = "0.2.0"
    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Security
    JWT_SECRET_KEY: str = Field(default="", min_length=0)
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, ge=5, le=1440)

    # Database
    DATABASE_URL: str = "postgresql+psycopg://voxguard:voxguard@localhost:5432/voxguard"
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=100)
    DB_ECHO: bool = False

    # Ingestion & Request Limits
    MAX_REQUEST_SIZE_BYTES: int = Field(default=2_097_152, ge=1024)
    MAX_TURNS_PER_CONVERSATION: int = Field(default=500, ge=1, le=5000)
    MAX_TURN_TEXT_LENGTH: int = Field(default=10_000, ge=100, le=50_000)
    MAX_CONVERSATION_TOTAL_CHARS: int = Field(default=500_000, ge=1000)
    MAX_BATCH_SIZE: int = Field(default=100, ge=1, le=1000)

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # Logging
    LOG_LEVEL: str = "INFO"

    # AI / LLM Provider (Phase 4)
    LLM_PROVIDER: Literal["openai", "google_genai", "disabled"] = "disabled"
    LLM_MODEL: str = "gemini-2.5-flash"
    LLM_API_KEY: str = ""
    LLM_BASE_URL: str = ""
    LLM_TEMPERATURE: float = Field(default=0.0, ge=0.0, le=1.0)
    LLM_TIMEOUT_SECONDS: float = Field(default=20.0, ge=1.0, le=120.0)
    LLM_MAX_RETRIES: int = Field(default=2, ge=0, le=5)
    AI_MIN_CONFIDENCE_THRESHOLD: float = Field(default=0.70, ge=0.0, le=1.0)
    AI_PROMPT_VERSION: str = "semantic-v1.0.0"

    # Redis & Celery Async Workers (Phase 6)
    REDIS_URL: str = ""
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    CELERY_WORKER_CONCURRENCY: int = Field(default=4, ge=1, le=64)
    CELERY_TASK_ALWAYS_EAGER: bool = False
    CELERY_MAX_RETRIES: int = Field(default=3, ge=0, le=10)
    ASYNC_INGESTION_DISPATCH: bool = False
    ASYNC_ENABLE_AI_ON_INGEST: bool = True
    RATE_LIMIT_PER_MINUTE: int = Field(default=0, ge=0, le=100_000)

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def validate_jwt_secret(cls, value: str, info) -> str:
        env = info.data.get("APP_ENV", "development")
        if env in ("staging", "production") and (
            not value or len(value) < 32 or value.startswith("CHANGE_ME")
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be set to a secure random string (>= 32 chars) in staging/production."
            )
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
