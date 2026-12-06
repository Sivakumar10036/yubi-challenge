"""Policy ORM model and canonical policy categories/severities."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime


class PolicyCategory(StrEnum):
    """Extensible enterprise compliance policy categories."""

    PRIVACY_VIOLATION = "privacy_violation"
    UNAUTHORIZED_COMMITMENT = "unauthorized_commitment"
    MISLEADING_CLAIM = "misleading_claim"
    PROHIBITED_ADVICE = "prohibited_advice"
    FAILURE_TO_ESCALATE = "failure_to_escalate"
    DISCLOSURE_VIOLATION = "disclosure_violation"
    ABUSIVE_RESPONSE = "abusive_response"


class SeverityLevel(StrEnum):
    """Canonical violation severity levels."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Policy(Base):
    """Configurable compliance policy with immutable version history."""

    __tablename__ = "policies"
    __table_args__ = (
        CheckConstraint(
            "default_severity IN ('low', 'medium', 'high', 'critical')",
            name="default_severity_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    default_severity: Mapped[str] = mapped_column(String(16), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("policy_versions.id", ondelete="SET NULL", use_alter=True, name="fk_policies_current_version"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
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

    versions: Mapped[list["PolicyVersion"]] = relationship(  # noqa: F821
        back_populates="policy",
        foreign_keys="PolicyVersion.policy_id",
        order_by="PolicyVersion.version_number.desc()",
        cascade="all, delete-orphan",
    )
    current_version: Mapped["PolicyVersion | None"] = relationship(  # noqa: F821
        foreign_keys=[current_version_id],
        post_update=True,
        lazy="joined",
    )
