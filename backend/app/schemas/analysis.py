"""Pydantic schemas for LangGraph hybrid analysis requests and responses."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.finding import FindingRead


class ConversationAnalyzeRequest(BaseModel):
    """Optional configuration parameters for LangGraph hybrid analysis."""

    policy_ids: list[UUID] | None = Field(
        default=None,
        description="Optional subset of policy IDs to analyze (inactive policies remain ignored).",
    )
    enable_ai: bool = Field(
        default=True,
        description="Whether to run the AI semantic analysis stage when applicable.",
    )


class AnalysisRunSummaryResponse(BaseModel):
    """Structured analysis summary distinguishing deterministic vs AI semantic findings."""

    analysis_run_id: UUID
    conversation_id: UUID
    external_conversation_id: str
    status: str
    analysis_method: str
    ai_status: str
    engine_version: str
    model_name: str | None
    prompt_version: str | None
    run_fingerprint: str
    idempotent_replay: bool
    rules_evaluated_count: int
    findings_count: int
    deterministic_findings_count: int
    ai_findings_count: int
    deterministic_latency_ms: int
    ai_latency_ms: int
    ai_summary: str | None
    ai_error_details: str | None
    ai_decision_reason: str | None = None
    policy_snapshot: list[dict[str, Any]]
    started_at: datetime
    completed_at: datetime | None
    deterministic_findings: list[FindingRead]
    ai_findings: list[FindingRead]
