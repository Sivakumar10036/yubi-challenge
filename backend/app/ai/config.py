"""AI configuration derived strictly from environment-backed Settings."""

from dataclasses import dataclass

from app.core.config import Settings, get_settings


@dataclass(frozen=True)
class AIConfig:
    """Immutable AI provider and threshold settings."""

    provider: str
    model_name: str
    api_key: str
    base_url: str
    temperature: float
    timeout_seconds: float
    max_retries: int
    min_confidence_threshold: float
    prompt_version: str


def get_ai_config(settings: Settings | None = None) -> AIConfig:
    """Build AIConfig from application settings."""
    cfg = settings or get_settings()
    return AIConfig(
        provider=cfg.LLM_PROVIDER,
        model_name=cfg.LLM_MODEL,
        api_key=cfg.LLM_API_KEY,
        base_url=cfg.LLM_BASE_URL,
        temperature=cfg.LLM_TEMPERATURE,
        timeout_seconds=cfg.LLM_TIMEOUT_SECONDS,
        max_retries=cfg.LLM_MAX_RETRIES,
        min_confidence_threshold=cfg.AI_MIN_CONFIDENCE_THRESHOLD,
        prompt_version=cfg.AI_PROMPT_VERSION,
    )
