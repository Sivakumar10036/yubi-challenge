"""Strict Pydantic schemas for LLM structured outputs and validated AI results."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.models.policy import PolicyCategory, SeverityLevel


class RecommendedReviewAction(StrEnum):
    """Recommended downstream human review routing action."""

    HUMAN_REVIEW = "human_review"
    ESCALATE = "escalate"
    MONITOR = "monitor"
    NONE = "none"


class SemanticCandidateFinding(BaseModel):
    """Structured candidate finding emitted by the LLM and validated as untrusted data."""

    policy_id: UUID
    policy_version_id: UUID
    rule_id: str | None = Field(default=None, max_length=64)
    violation_detected: bool
    category: PolicyCategory
    severity: SeverityLevel
    explanation: str = Field(..., min_length=5, max_length=1500)
    evidence_turn_ids: list[UUID] = Field(default_factory=list)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    uncertainty_reason: str | None = Field(default=None, max_length=600)
    recommended_review_action: RecommendedReviewAction = RecommendedReviewAction.HUMAN_REVIEW

    @field_validator("category", "severity", "recommended_review_action", mode="before")
    @classmethod
    def normalize_enums(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("explanation")
    @classmethod
    def validate_explanation(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("explanation must contain meaningful text.")
        return cleaned


class SemanticAnalysisLLMOutput(BaseModel):
    """Top-level structured output schema enforced on the LLM response."""

    analysis_summary: str = Field(..., min_length=5, max_length=2000)
    findings: list[SemanticCandidateFinding] = Field(default_factory=list)


class ValidatedSemanticAnalysisResult(BaseModel):
    """Runtime-verified semantic analysis envelope (trusted metadata from backend)."""

    conversation_id: UUID
    analysis_summary: str
    analysis_status: Literal["completed", "skipped", "failed", "unavailable"]
    model_name: str
    prompt_version: str
    candidate_findings: list[SemanticCandidateFinding] = Field(default_factory=list)
    rejected_candidates_count: int = 0
