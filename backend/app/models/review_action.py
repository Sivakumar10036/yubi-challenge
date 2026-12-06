"""ReviewAction ORM model capturing human review decisions and task transitions."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime


class ReviewActionType(StrEnum):
    """Supported human review workflow actions."""

    ASSIGN = "ASSIGN"
    REASSIGN = "REASSIGN"
    RELEASE = "RELEASE"
    START_REVIEW = "START_REVIEW"
    VERIFY = "VERIFY"
    MARK_FALSE_POSITIVE = "MARK_FALSE_POSITIVE"
    DISMISS = "DISMISS"
    REOPEN = "REOPEN"


class ReviewAction(Base):
    """Immutable historical record of every human review action on a finding."""

    __tablename__ = "review_actions"
    __table_args__ = (
        Index("ix_review_actions_finding_created", "finding_id", "created_at"),
        Index("ix_review_actions_reviewer_created", "reviewer_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    finding_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("findings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(32), nullable=False)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    finding: Mapped["Finding"] = relationship(back_populates="review_actions")  # noqa: F821
    reviewer: Mapped["User"] = relationship(foreign_keys=[reviewer_id], lazy="joined")  # noqa: F821
