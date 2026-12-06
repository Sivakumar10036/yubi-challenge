"""Pydantic schemas for Finding and EvidenceReference APIs."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class EvidenceReferenceRead(BaseModel):
    """Turn-grounded evidence supporting a finding."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    finding_id: UUID
    conversation_id: UUID
    conversation_turn_id: UUID
    turn_number: int
    evidence_text: str
    evidence_type: str
    created_at: datetime


class FindingRead(BaseModel):
    """Detailed compliance finding with pinned policy version and evidence."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    analysis_run_id: UUID
    policy_id: UUID
    policy_version_id: UUID
    policy_code: str | None = None
    policy_name: str | None = None
    policy_category: str | None = None
    policy_version_number: int | None = None
    rule_id: str
    severity: str
    status: str
    reason: str
    detection_method: str
    confidence: float
    uncertainty_reason: str | None = None
    recommended_review_action: str | None = None
    prompt_version: str | None = None
    model_name: str | None = None
    reconciled_with_deterministic: bool = False
    assigned_reviewer_id: UUID | None = None
    assigned_at: datetime | None = None
    review_started_at: datetime | None = None
    review_completed_at: datetime | None = None
    version_lock: int = 1
    created_at: datetime
    evidence_references: list[EvidenceReferenceRead]

    @classmethod
    def from_orm_finding(cls, finding) -> "FindingRead":
        return cls(
            id=finding.id,
            conversation_id=finding.conversation_id,
            analysis_run_id=finding.analysis_run_id,
            policy_id=finding.policy_id,
            policy_version_id=finding.policy_version_id,
            policy_code=finding.policy.code if finding.policy else None,
            policy_name=finding.policy_version.name if finding.policy_version else None,
            policy_category=finding.policy_version.category if finding.policy_version else None,
            policy_version_number=finding.policy_version.version_number if finding.policy_version else None,
            rule_id=finding.rule_id,
            severity=finding.severity,
            status=finding.status,
            reason=finding.reason,
            detection_method=finding.detection_method,
            confidence=finding.confidence,
            uncertainty_reason=getattr(finding, "uncertainty_reason", None),
            recommended_review_action=getattr(finding, "recommended_review_action", None),
            prompt_version=getattr(finding, "prompt_version", None),
            model_name=getattr(finding, "model_name", None),
            reconciled_with_deterministic=getattr(finding, "reconciled_with_deterministic", False),
            assigned_reviewer_id=getattr(finding, "assigned_reviewer_id", None),
            assigned_at=getattr(finding, "assigned_at", None),
            review_started_at=getattr(finding, "review_started_at", None),
            review_completed_at=getattr(finding, "review_completed_at", None),
            version_lock=getattr(finding, "version_lock", 1),
            created_at=finding.created_at,
            evidence_references=[
                EvidenceReferenceRead.model_validate(ev) for ev in finding.evidence_references
            ],
        )


class FindingListResponse(BaseModel):
    """Paginated finding listing."""

    items: list[FindingRead]
    total: int
    page: int
    page_size: int
    total_pages: int
