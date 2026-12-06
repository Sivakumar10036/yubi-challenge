"""Replaceable LangChain chat model provider factory."""

from langchain_core.language_models.chat_models import BaseChatModel

from app.ai.config import AIConfig, get_ai_config


class LLMProviderError(Exception):
    """Base error raised for LLM provider configuration or runtime failures."""

    def __init__(self, message: str, *, code: str = "LLM_PROVIDER_ERROR") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class LLMProviderUnavailableError(LLMProviderError):
    """Raised when no LLM provider or API key is configured."""

    def __init__(self, message: str = "LLM provider is disabled or missing credentials.") -> None:
        super().__init__(message, code="LLM_UNAVAILABLE")


class LLMTimeoutError(LLMProviderError):
    """Raised when an LLM invocation exceeds the configured timeout."""

    def __init__(self, message: str = "LLM request timed out.") -> None:
        super().__init__(message, code="LLM_TIMEOUT")


class LLMInvalidOutputError(LLMProviderError):
    """Raised when the LLM returns malformed or schema-invalid output."""

    def __init__(self, message: str = "LLM returned invalid structured output.") -> None:
        super().__init__(message, code="LLM_INVALID_OUTPUT")


def build_chat_model(ai_config: AIConfig | None = None) -> BaseChatModel:
    """Instantiate a LangChain BaseChatModel based on environment configuration."""
    cfg = ai_config or get_ai_config()

    if cfg.provider == "disabled":
        raise LLMProviderUnavailableError("LLM_PROVIDER is set to 'disabled'.")

    if not cfg.api_key or cfg.api_key.startswith("CHANGE_ME"):
        raise LLMProviderUnavailableError(
            f"LLM_API_KEY is not configured for provider '{cfg.provider}'."
        )

    if cfg.provider == "google_genai":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=cfg.model_name,
            google_api_key=cfg.api_key,
            temperature=cfg.temperature,
            timeout=cfg.timeout_seconds,
            max_retries=0,
        )

    if cfg.provider == "openai":
        from langchain_openai import ChatOpenAI

        kwargs: dict = {
            "model": cfg.model_name,
            "api_key": cfg.api_key,
            "temperature": cfg.temperature,
            "timeout": cfg.timeout_seconds,
            "max_retries": 0,
        }
        if cfg.base_url:
            kwargs["base_url"] = cfg.base_url
        return ChatOpenAI(**kwargs)

    raise LLMProviderUnavailableError(f"Unsupported LLM_PROVIDER '{cfg.provider}'.")
