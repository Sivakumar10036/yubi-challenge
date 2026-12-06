"""LangChain semantic analysis runnable with structured output, timeout, and bounded retries."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import json
import logging
import time
from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from pydantic import ValidationError

from app.ai.config import AIConfig
from app.ai.llm_provider import (
    LLMInvalidOutputError,
    LLMProviderError,
    LLMProviderUnavailableError,
    LLMTimeoutError,
    build_chat_model,
)
from app.ai.prompts.semantic_analysis import (
    PROMPT_VERSION,
    SEMANTIC_ANALYSIS_PROMPT,
    serialize_policies_for_prompt,
    serialize_transcript_for_prompt,
)
from app.ai.schemas.semantic_result import SemanticAnalysisLLMOutput
from app.rules.base import RuleResult
from app.rules.context import ConversationContext
from app.rules.engine import ActivePolicySpec

logger = logging.getLogger("voxguard.ai.chain")

_TRANSIENT_MARKERS = ("rate limit", "429", "503", "502", "temporarily unavailable", "timeout", "timed out")


def _sanitize_error_message(exc: Exception) -> str:
    """Return a concise, secret-free error summary."""
    raw = str(exc).strip()
    if len(raw) > 200:
        raw = raw[:197] + "..."
    return f"{type(exc).__name__}: {raw}" if raw else type(exc).__name__


def _is_transient_error(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, FuturesTimeoutError, LLMTimeoutError)):
        return True
    msg = str(exc).lower()
    return any(marker in msg for marker in _TRANSIENT_MARKERS)


class SemanticAnalysisChain:
    """Executes structured semantic compliance analysis via LangChain."""

    def __init__(
        self,
        *,
        ai_config: AIConfig,
        chat_model: BaseChatModel | None = None,
    ) -> None:
        self.ai_config = ai_config
        self._injected_model = chat_model

    def _get_model(self) -> BaseChatModel:
        if self._injected_model is not None:
            return self._injected_model
        return build_chat_model(self.ai_config)

    def _invoke_once(
        self,
        model: BaseChatModel,
        prompt_inputs: dict[str, str],
    ) -> SemanticAnalysisLLMOutput:
        messages = SEMANTIC_ANALYSIS_PROMPT.format_messages(**prompt_inputs)

        # Prefer native structured output when the chat model implements it.
        try:
            structured_runnable = model.with_structured_output(SemanticAnalysisLLMOutput)
            raw_result = structured_runnable.invoke(messages)
            if isinstance(raw_result, SemanticAnalysisLLMOutput):
                return raw_result
            if isinstance(raw_result, dict):
                return SemanticAnalysisLLMOutput.model_validate(raw_result)
            raise LLMInvalidOutputError("Structured output returned unexpected non-model type.")
        except NotImplementedError:
            pass
        except (ValidationError, OutputParserException) as exc:
            raise LLMInvalidOutputError(f"Invalid structured output: {exc}") from exc

        # Fallback: invoke model directly and validate JSON content with Pydantic.
        response = model.invoke(messages)
        content = response.content if isinstance(response, BaseMessage) else str(response)
        if not isinstance(content, str):
            content = json.dumps(content)
        stripped = content.strip()
        if stripped.startswith("```"):
            lines = stripped.splitlines()
            if len(lines) >= 3:
                stripped = "\n".join(lines[1:-1]).strip()
        try:
            return SemanticAnalysisLLMOutput.model_validate_json(stripped)
        except ValidationError as exc:
            raise LLMInvalidOutputError(f"Malformed JSON structured output: {exc}") from exc

    def analyze(
        self,
        *,
        context: ConversationContext,
        policy_specs: list[ActivePolicySpec],
        deterministic_results: tuple[RuleResult, ...],
    ) -> tuple[SemanticAnalysisLLMOutput, str, str]:
        """Run semantic analysis with timeout guard and bounded retries.

        Returns (parsed_output, model_name, prompt_version).
        """
        model = self._get_model()
        model_name = (
            getattr(model, "model_name", None)
            or getattr(model, "model", None)
            or self.ai_config.model_name
        )

        det_summary = [
            {
                "policy_id": str(r.policy_id),
                "rule_id": r.rule_id,
                "severity": r.severity,
                "reason": r.reason,
                "evidence_turn_ids": [str(tid) for tid in r.evidence_turn_ids],
            }
            for r in deterministic_results
            if r.triggered
        ]
        turns_payload = [
            {
                "turn_id": str(turn.id),
                "turn_number": turn.turn_number,
                "speaker": turn.speaker,
                "text": turn.raw_text,
            }
            for turn in context.turns
        ]
        prompt_inputs: dict[str, Any] = {
            "policies_json": serialize_policies_for_prompt(policy_specs),
            "deterministic_summary_json": json.dumps(det_summary, indent=2),
            "transcript_json": serialize_transcript_for_prompt(
                conversation_id=str(context.conversation_id),
                metadata=context.metadata,
                turns=turns_payload,
            ),
        }

        attempts = self.ai_config.max_retries + 1
        last_exc: Exception | None = None

        for attempt in range(attempts):
            executor = ThreadPoolExecutor(max_workers=1)
            try:
                future = executor.submit(self._invoke_once, model, prompt_inputs)
                output = future.result(timeout=self.ai_config.timeout_seconds)
                return output, str(model_name), PROMPT_VERSION
            except FuturesTimeoutError as exc:
                last_exc = LLMTimeoutError(
                    f"LLM request exceeded timeout of {self.ai_config.timeout_seconds}s."
                )
                logger.warning(
                    "LLM timeout on attempt %s/%s for conversation %s",
                    attempt + 1,
                    attempts,
                    context.conversation_id,
                )
            except LLMInvalidOutputError:
                raise
            except LLMProviderUnavailableError:
                raise
            except Exception as exc:
                if _is_transient_error(exc) and attempt < attempts - 1:
                    last_exc = exc
                    time.sleep(min(0.2 * (attempt + 1), 1.0))
                    continue
                if isinstance(exc, TimeoutError):
                    raise LLMTimeoutError(_sanitize_error_message(exc)) from exc
                raise LLMProviderError(_sanitize_error_message(exc)) from exc
            finally:
                executor.shutdown(wait=False, cancel_futures=True)

            if attempt < attempts - 1:
                time.sleep(min(0.2 * (attempt + 1), 1.0))

        if isinstance(last_exc, LLMTimeoutError):
            raise last_exc
        raise LLMProviderError(_sanitize_error_message(last_exc or RuntimeError("Unknown LLM failure")))
