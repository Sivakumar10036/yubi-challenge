"""Typed LangGraph workflow state definition."""

from typing import Any, TypedDict
from uuid import UUID

from app.ai.schemas.semantic_result import SemanticAnalysisLLMOutput
from app.ai.services.result_validator import ValidationAndReconciliationReport
from app.models.conversation import Conversation
from app.rules.context import ConversationContext
from app.rules.engine import ActivePolicySpec, EngineEvaluationOutput


class AnalysisWorkflowState(TypedDict, total=False):
    """Shared state passed across LangGraph nodes."""

    # Inputs
    conversation_id: UUID
    policy_ids: list[UUID] | None
    enable_ai: bool
    actor_user_id: UUID | None
    idempotency_key: str | None

    # Loaded & Preprocessed Context
    conversation: Conversation
    context: ConversationContext
    policy_specs: list[ActivePolicySpec]

    # Deterministic Stage
    deterministic_output: EngineEvaluationOutput

    # AI Decision & Execution
    should_run_ai: bool
    ai_decision_reason: str
    ai_status: str
    ai_latency_ms: int
    model_name: str | None
    prompt_version: str | None
    raw_llm_output: SemanticAnalysisLLMOutput | None
    ai_error_details: str | None

    # Validation & Persistence
    validation_report: ValidationAndReconciliationReport | None
    run_fingerprint: str
    idempotent_replay: bool
    persisted_run_id: UUID
    final_response: dict[str, Any]
    validation_error: str | None
