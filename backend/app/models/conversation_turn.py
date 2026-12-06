"""ConversationTurn ORM model."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime


class SpeakerRole(StrEnum):
    """Allowed speaker identifiers for conversation turns."""

    CUSTOMER = "customer"
    AGENT = "agent"
    SYSTEM = "system"


class ConversationTurn(Base):
    """Single ordered speaker turn within a conversation."""

    __tablename__ = "conversation_turns"
    __table_args__ = (
        UniqueConstraint("conversation_id", "turn_number", name="uq_conversation_turns_conv_turn_num"),
        UniqueConstraint("id", "conversation_id", name="uq_conversation_turns_id_conv"),
        CheckConstraint("turn_number >= 1", name="turn_number_positive"),
        CheckConstraint("speaker IN ('customer', 'agent', 'system')", name="speaker_valid"),
        Index("ix_conversation_turns_conv_turn", "conversation_id", "turn_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    turn_number: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    conversation: Mapped["Conversation"] = relationship(back_populates="turns")  # noqa: F821
