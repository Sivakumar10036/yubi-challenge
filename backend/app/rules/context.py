"""Deterministic evaluation context builder (immutable view over conversation turns)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from app.models.conversation import Conversation


@dataclass(frozen=True)
class NormalizedTurn:
    """Read-only normalized representation of a ConversationTurn."""

    id: UUID
    turn_number: int
    speaker: str
    raw_text: str
    normalized_text: str
    timestamp: datetime | None


@dataclass(frozen=True)
class ConversationContext:
    """Immutable evaluation context passed to deterministic rules."""

    conversation_id: UUID
    external_conversation_id: str
    fingerprint: str
    turns: tuple[NormalizedTurn, ...]
    metadata: dict[str, Any]
    turns_by_id: dict[UUID, NormalizedTurn]
    turns_by_number: dict[int, NormalizedTurn]


def normalize_text(text: str) -> str:
    """Normalize whitespace and casing for reproducible rule matching without altering raw text."""
    return " ".join(text.lower().split())


def build_conversation_context(conversation: Conversation) -> ConversationContext:
    """Build an immutable normalized context without mutating ORM conversation or turn models."""
    ordered_turns = sorted(conversation.turns, key=lambda t: t.turn_number)
    normalized_turns = tuple(
        NormalizedTurn(
            id=turn.id,
            turn_number=turn.turn_number,
            speaker=turn.speaker.lower(),
            raw_text=turn.text,
            normalized_text=normalize_text(turn.text),
            timestamp=turn.timestamp,
        )
        for turn in ordered_turns
    )
    return ConversationContext(
        conversation_id=conversation.id,
        external_conversation_id=conversation.external_conversation_id,
        fingerprint=conversation.fingerprint,
        turns=normalized_turns,
        metadata=dict(conversation.metadata_json or {}),
        turns_by_id={turn.id: turn for turn in normalized_turns},
        turns_by_number={turn.turn_number: turn for turn in normalized_turns},
    )
