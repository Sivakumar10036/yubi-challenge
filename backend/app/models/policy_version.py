"""Immutable PolicyVersion ORM model."""

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONBVariant, UTCDateTime


class PolicyVersion(Base):
    """Append-only immutable snapshot of a policy's rule configuration."""

    __tablename__ = "policy_versions"
    __table_args__ = (
        UniqueConstraint("policy_id", "version_number", name="uq_policy_versions_policy_version_num"),
        UniqueConstraint("id", "policy_id", name="uq_policy_versions_id_policy"),
        CheckConstraint("version_number >= 1", name="version_number_positive"),
        CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="version_severity_valid"),
        Index("ix_policy_versions_policy_ver", "policy_id", "version_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    policy_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("policies.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    rule_configuration: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False)
    config_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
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

    policy: Mapped["Policy"] = relationship(  # noqa: F821
        back_populates="versions",
        foreign_keys=[policy_id],
    )
