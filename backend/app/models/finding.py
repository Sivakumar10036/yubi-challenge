"""Finding and EvidenceReference ORM models."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime


class FindingStatus(StrEnum):
    """Verification lifecycle statuses for findings."""

    DETECTED = "detected"
    SUSPECTED = "suspected"
    REVIEW_REQUIRED = "review_required"
    UNDER_REVIEW = "under_review"
    VERIFIED = "verified"
    FALSE_POSITIVE = "false_positive"
    DISMISSED = "dismissed"


class DetectionMethod(StrEnum):
    """Mechanism that generated the finding."""

    DETERMINISTIC = "deterministic"
    AI_SEMANTIC = "AI_SEMANTIC"
    HYBRID = "hybrid"


class EvidenceType(StrEnum):
    """Supported types of supporting turn evidence."""

    TURN_QUOTE = "turn_quote"
    MISSING_DISCLOSURE_CONTEXT = "missing_disclosure_context"
    MISSING_ESCALATION_CONTEXT = "missing_escalation_context"
    AI_SEMANTIC_EVIDENCE = "ai_semantic_evidence"


class Finding(Base):
    """Policy violation finding produced by deterministic or semantic evaluation."""

    __tablename__ = "findings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["policy_version_id", "policy_id"],
            ["policy_versions.id", "policy_versions.policy_id"],
            name="fk_findings_policy_version_matches_policy",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("analysis_run_id", "dedup_key", name="uq_findings_run_dedup"),
        UniqueConstraint("id", "conversation_id", name="uq_findings_id_conv"),
        CheckConstraint(
            "status IN ('detected', 'suspected', 'review_required', 'under_review', 'verified', 'false_positive', 'dismissed')",
            name="finding_status_valid",
        ),
        CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="finding_severity_valid",
        ),
        Index("ix_findings_status_severity_created", "status", "severity", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("policies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    policy_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("policy_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    detection_method: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=DetectionMethod.DETERMINISTIC.value,
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    uncertainty_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommended_review_action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reconciled_with_deterministic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    assigned_reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assigned_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    review_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    review_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    version_lock: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    dedup_key: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    analysis_run: Mapped["AnalysisRun"] = relationship(back_populates="findings")  # noqa: F821
    policy: Mapped["Policy"] = relationship(  # noqa: F821
        foreign_keys=[policy_id],
        lazy="joined",
    )
    policy_version: Mapped["PolicyVersion"] = relationship(  # noqa: F821
        foreign_keys=[policy_version_id],
        overlaps="policy",
        lazy="joined",
    )
    assigned_reviewer: Mapped["User | None"] = relationship(  # noqa: F821
        foreign_keys=[assigned_reviewer_id],
        lazy="joined",
    )
    evidence_references: Mapped[list["EvidenceReference"]] = relationship(
        back_populates="finding",
        cascade="all, delete-orphan",
        order_by="EvidenceReference.turn_number.asc()",
    )
    review_actions: Mapped[list["ReviewAction"]] = relationship(  # noqa: F821
        back_populates="finding",
        cascade="all, delete-orphan",
        order_by="ReviewAction.created_at.asc()",
    )


class EvidenceReference(Base):
    """Turn-grounded evidence supporting a finding within the same conversation."""

    __tablename__ = "evidence_references"
    __table_args__ = (
        ForeignKeyConstraint(
            ["finding_id", "conversation_id"],
            ["findings.id", "findings.conversation_id"],
            name="fk_evidence_finding_same_conv",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["conversation_turn_id", "conversation_id"],
            ["conversation_turns.id", "conversation_turns.conversation_id"],
            name="fk_evidence_turn_same_conv",
            ondelete="CASCADE",
        ),
        Index("ix_evidence_refs_finding_turn", "finding_id", "turn_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    finding_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    conversation_turn_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    turn_number: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence_text: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False, default=EvidenceType.TURN_QUOTE.value)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    finding: Mapped["Finding"] = relationship(back_populates="evidence_references")
