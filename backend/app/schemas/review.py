"""Pydantic schemas for Human Review Queue, assignment, evidence inspection, and decisions."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.finding import EvidenceReferenceRead


class ReviewDecisionType(StrEnum):
    """Allowed human reviewer outcome decisions."""

    VERIFY = "VERIFY"
    MARK_FALSE_POSITIVE = "MARK_FALSE_POSITIVE"
    DISMISS = "DISMISS"


class ReviewAssignRequest(BaseModel):
    """Assign or reassign a finding to an authorized reviewer."""

    reviewer_id: UUID
    comment: str | None = Field(default=None, max_length=1000)


class ReviewReleaseRequest(BaseModel):
    """Release a finding back to the unassigned review queue."""

    comment: str | None = Field(default=None, max_length=1000)


class ReviewStartRequest(BaseModel):
    """Optional metadata when starting review on a finding."""

    expected_version_lock: int | None = Field(default=None, ge=1)


class ReviewDecisionRequest(BaseModel):
    """Submit a formal verification decision on a finding under review."""

    action: ReviewDecisionType
    comment: str = Field(..., min_length=5, max_length=2000)
    expected_version_lock: int | None = Field(default=None, ge=1)

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("comment")
    @classmethod
    def validate_comment(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("A meaningful review comment (at least 5 characters) is required.")
        return cleaned


class ReviewReopenRequest(BaseModel):
    """Reopen a completed finding back to REVIEW_REQUIRED with mandatory reason."""

    reason: str = Field(..., min_length=5, max_length=2000)
    expected_version_lock: int | None = Field(default=None, ge=1)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("A mandatory reopen reason (at least 5 characters) is required.")
        return cleaned


class ReviewActionRead(BaseModel):
    """Historical human review action entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    finding_id: UUID
    reviewer_id: UUID
    reviewer_name: str | None = None
    reviewer_email: str | None = None
    action: str
    previous_status: str
    new_status: str
    comment: str | None
    created_at: datetime

    @classmethod
    def from_orm_action(cls, action_obj) -> "ReviewActionRead":
        return cls(
            id=action_obj.id,
            finding_id=action_obj.finding_id,
            reviewer_id=action_obj.reviewer_id,
            reviewer_name=action_obj.reviewer.full_name if action_obj.reviewer else None,
            reviewer_email=action_obj.reviewer.email if action_obj.reviewer else None,
            action=action_obj.action,
            previous_status=action_obj.previous_status,
            new_status=action_obj.new_status,
            comment=action_obj.comment,
            created_at=action_obj.created_at,
        )


class ReviewQueueItemRead(BaseModel):
    """Summary entry in the Human Review Queue."""

    finding_id: UUID
    conversation_id: UUID
    external_conversation_id: str
    policy_id: UUID
    policy_code: str | None
    policy_name: str | None
    policy_category: str | None
    policy_version_id: UUID
    policy_version_number: int | None
    rule_id: str
    severity: str
    status: str
    detection_method: str
    confidence: float
    assigned_reviewer_id: UUID | None
    assigned_reviewer_name: str | None
    assigned_at: datetime | None
    review_started_at: datetime | None
    review_completed_at: datetime | None
    version_lock: int
    created_at: datetime


class ReviewQueueResponse(BaseModel):
    """Paginated Human Review Queue response."""

    items: list[ReviewQueueItemRead]
    total: int
    page: int
    page_size: int
    total_pages: int


class ReviewTurnContextRead(BaseModel):
    """Conversation turn shown in reviewer inspection context."""

    id: UUID
    turn_number: int
    speaker: str
    text: str
    timestamp: datetime | None
    is_evidence: bool


class ReviewPolicyContextRead(BaseModel):
    """Exact policy and immutable policy version metadata for reviewer inspection."""

    policy_id: UUID
    policy_code: str
    policy_name: str
    category: str
    policy_version_id: UUID
    version_number: int
    severity: str
    description: str
    rule_id: str
    rule_configuration: dict[str, Any]


class ReviewContextRead(BaseModel):
    """Complete evidence inspection context for a finding."""

    finding_id: UUID
    conversation_id: UUID
    external_conversation_id: str
    status: str
    severity: str
    rule_id: str
    detection_method: str
    automated_explanation: str
    confidence: float
    uncertainty_reason: str | None
    recommended_review_action: str | None
    prompt_version: str | None
    model_name: str | None
    assigned_reviewer_id: UUID | None
    assigned_reviewer_name: str | None
    assigned_at: datetime | None
    review_started_at: datetime | None
    review_completed_at: datetime | None
    version_lock: int
    created_at: datetime
    policy: ReviewPolicyContextRead
    evidence_references: list[EvidenceReferenceRead]
    conversation_turns: list[ReviewTurnContextRead]
    review_actions: list[ReviewActionRead]


class ReviewDecisionResponse(BaseModel):
    """Response returned after a review assignment, start, decision, or reopen."""

    finding_id: UUID
    previous_status: str
    new_status: str
    reviewer_id: UUID
    assigned_reviewer_id: UUID | None
    action: str
    version_lock: int
    review_action_id: UUID
    audit_event_id: UUID
    created_at: datetime
