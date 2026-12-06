"""Conversation ORM model."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONBVariant, UTCDateTime


class ConversationStatus(StrEnum):
    """Lifecycle status of an ingested conversation.

    In Phase 2, conversations stop at RECEIVED_UNSCHEDULED.
    In Phase 3, deterministic evaluation transitions status to EVALUATED_DETERMINISTIC.
    Async queue/LLM statuses (QUEUED, PROCESSING, COMPLETED, FAILED) are used in Phases 4+.
    """

    RECEIVED_UNSCHEDULED = "received_unscheduled"
    EVALUATED_DETERMINISTIC = "evaluated_deterministic"
    ANALYZED_HYBRID = "analyzed_hybrid"
    ANALYZED_PARTIAL = "analyzed_partial"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Conversation(Base):
    """Persisted voice-agent conversation transcript and metadata."""

    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_status_received_at", "status", "received_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    external_conversation_id: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False, index=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), unique=True, nullable=True, index=True
    )
    source_system: Mapped[str] = mapped_column(String(64), nullable=False, default="api")
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ConversationStatus.RECEIVED_UNSCHEDULED.value,
        index=True,
    )
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONBVariant, nullable=False, default=dict)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    received_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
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

    turns: Mapped[list["ConversationTurn"]] = relationship(  # noqa: F821
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationTurn.turn_number.asc()",
    )
