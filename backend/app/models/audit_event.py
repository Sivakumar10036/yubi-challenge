"""Append-only AuditEvent ORM model with tamper-evident SHA-256 hash chaining."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, Uuid, event
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base, JSONBVariant, UTCDateTime


class AuditEventType(StrEnum):
    """Canonical audit event types recorded across VoxGuard."""

    FINDING_CREATED = "FINDING_CREATED"
    REVIEWER_ASSIGNED = "REVIEWER_ASSIGNED"
    REVIEWER_REASSIGNED = "REVIEWER_REASSIGNED"
    REVIEWER_RELEASED = "REVIEWER_RELEASED"
    REVIEW_STARTED = "REVIEW_STARTED"
    FINDING_VERIFIED = "FINDING_VERIFIED"
    FINDING_MARKED_FALSE_POSITIVE = "FINDING_MARKED_FALSE_POSITIVE"
    FINDING_DISMISSED = "FINDING_DISMISSED"
    FINDING_REOPENED = "FINDING_REOPENED"
    REVIEW_ACTION_REJECTED = "REVIEW_ACTION_REJECTED"


class AuditEvent(Base):
    """Append-only tamper-evident audit log entry."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_entity", "entity_type", "entity_id", "sequence_number"),
        Index("ix_audit_events_timestamp", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sequence_number: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    previous_state: Mapped[dict[str, Any] | None] = mapped_column(JSONBVariant, nullable=True)
    new_state: Mapped[dict[str, Any] | None] = mapped_column(JSONBVariant, nullable=True)
    action_details: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


@event.listens_for(Session, "before_flush")
def _prevent_audit_event_mutation(session: Session, _flush_context, _instances) -> None:
    """Application-level enforcement guaranteeing AuditEvent rows are strictly append-only."""
    for obj in session.dirty:
        if isinstance(obj, AuditEvent):
            raise RuntimeError("AuditEvent records are append-only and cannot be modified.")
    for obj in session.deleted:
        if isinstance(obj, AuditEvent):
            raise RuntimeError("AuditEvent records are append-only and cannot be deleted.")
