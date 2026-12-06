"""Pydantic schemas for deterministic conversation evaluation endpoint."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.finding import FindingRead


class ConversationEvaluateRequest(BaseModel):
    """Optional request parameters for deterministic conversation evaluation."""

    policy_ids: list[UUID] | None = Field(
        default=None,
        description="Optional subset of policy IDs to evaluate (inactive policies are still ignored).",
    )


class EvaluationSummaryResponse(BaseModel):
    """Structured summary of a deterministic evaluation run."""

    analysis_run_id: UUID
    conversation_id: UUID
    external_conversation_id: str
    status: str
    engine_version: str
    run_fingerprint: str
    idempotent_replay: bool
    rules_evaluated_count: int
    findings_count: int
    deterministic_latency_ms: int
    policy_snapshot: list[dict[str, Any]]
    started_at: datetime
    completed_at: datetime | None
    findings: list[FindingRead]
