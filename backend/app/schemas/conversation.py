"""Conversation ingestion and retrieval Pydantic schemas."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.config import get_settings
from app.models.conversation import ConversationStatus
from app.models.conversation_turn import SpeakerRole


class ConversationTurnInput(BaseModel):
    """Single validated conversation turn input."""

    turn_number: int = Field(..., ge=1)
    speaker: SpeakerRole
    text: str = Field(..., min_length=1)
    timestamp: datetime | None = None

    @field_validator("speaker", mode="before")
    @classmethod
    def normalize_speaker(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Turn text must not be empty or whitespace-only.")
        max_len = get_settings().MAX_TURN_TEXT_LENGTH
        if len(cleaned) > max_len:
            raise ValueError(f"Turn text exceeds maximum length of {max_len} characters.")
        return cleaned

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class ConversationCreateRequest(BaseModel):
    """Validated payload for ingesting a single conversation transcript."""

    external_conversation_id: str = Field(..., min_length=1, max_length=128)
    source_system: str = Field(default="api", min_length=1, max_length=64)
    received_at: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    turns: list[ConversationTurnInput] = Field(..., min_length=1)

    @field_validator("external_conversation_id", "source_system")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Identifier must not be empty or whitespace-only.")
        return cleaned

    @field_validator("received_at")
    @classmethod
    def normalize_received_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_turns_invariants(self) -> "ConversationCreateRequest":
        settings = get_settings()
        if len(self.turns) > settings.MAX_TURNS_PER_CONVERSATION:
            raise ValueError(
                f"Conversation exceeds maximum turn count of {settings.MAX_TURNS_PER_CONVERSATION}."
            )

        seen_numbers: set[int] = set()
        total_chars = 0
        for turn in self.turns:
            if turn.turn_number in seen_numbers:
                raise ValueError(f"Duplicate turn_number detected: {turn.turn_number}.")
            seen_numbers.add(turn.turn_number)
            total_chars += len(turn.text)

        if total_chars > settings.MAX_CONVERSATION_TOTAL_CHARS:
            raise ValueError(
                f"Total conversation text exceeds {settings.MAX_CONVERSATION_TOTAL_CHARS} characters."
            )
        return self


class ConversationTurnRead(BaseModel):
    """Serialized conversation turn."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    turn_number: int
    speaker: str
    text: str
    timestamp: datetime | None
    created_at: datetime


class ConversationSummaryRead(BaseModel):
    """Summary metadata for a stored conversation."""

    id: UUID
    external_conversation_id: str
    source_system: str
    fingerprint: str
    status: str
    analysis_scheduled: bool
    turn_count: int
    received_at: datetime
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_orm_conversation(cls, conv, turn_count: int | None = None) -> "ConversationSummaryRead":
        count = turn_count if turn_count is not None else len(conv.turns)
        return cls(
            id=conv.id,
            external_conversation_id=conv.external_conversation_id,
            source_system=conv.source_system,
            fingerprint=conv.fingerprint,
            status=conv.status,
            analysis_scheduled=conv.status != ConversationStatus.RECEIVED_UNSCHEDULED.value,
            turn_count=count,
            received_at=conv.received_at,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )


class ConversationIngestResponse(BaseModel):
    """Response returned upon single conversation ingestion."""

    conversation: ConversationSummaryRead
    idempotent_replay: bool
    analysis_scheduled: bool
    job_id: UUID | None = None
    message: str


class ConversationDetailRead(BaseModel):
    """Full conversation metadata and ordered turns."""

    id: UUID
    external_conversation_id: str
    source_system: str
    fingerprint: str
    status: str
    analysis_scheduled: bool
    metadata: dict[str, Any]
    received_at: datetime
    created_at: datetime
    updated_at: datetime
    turns: list[ConversationTurnRead]

    @classmethod
    def from_orm_conversation(cls, conv) -> "ConversationDetailRead":
        ordered_turns = sorted(conv.turns, key=lambda t: t.turn_number)
        return cls(
            id=conv.id,
            external_conversation_id=conv.external_conversation_id,
            source_system=conv.source_system,
            fingerprint=conv.fingerprint,
            status=conv.status,
            analysis_scheduled=conv.status != ConversationStatus.RECEIVED_UNSCHEDULED.value,
            metadata=conv.metadata_json or {},
            received_at=conv.received_at,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            turns=[ConversationTurnRead.model_validate(t) for t in ordered_turns],
        )


class ConversationListResponse(BaseModel):
    """Paginated conversation list."""

    items: list[ConversationSummaryRead]
    total: int
    page: int
    page_size: int
    total_pages: int


class BatchConversationIngestRequest(BaseModel):
    """Batch conversation ingestion envelope.

    Each item is validated individually in the service layer so invalid items
    can be reported cleanly without discarding valid items in the same batch.
    """

    conversations: list[dict[str, Any]] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_batch_size(self) -> "BatchConversationIngestRequest":
        max_batch = get_settings().MAX_BATCH_SIZE
        if len(self.conversations) > max_batch:
            raise ValueError(f"Batch exceeds maximum allowed size of {max_batch} conversations.")
        return self


class BatchAcceptedItem(BaseModel):
    index: int
    external_conversation_id: str
    conversation_id: UUID
    status: str
    idempotent_replay: bool
    job_id: UUID | None = None


class BatchRejectedItem(BaseModel):
    index: int
    external_conversation_id: str | None = None
    error_code: str
    message: str
    details: Any = None


class BatchConversationIngestResponse(BaseModel):
    total_submitted: int
    accepted_count: int
    replayed_count: int
    rejected_count: int
    analysis_scheduled: bool
    accepted: list[BatchAcceptedItem]
    rejected: list[BatchRejectedItem]


ConversationSortField = Literal["received_at", "created_at"]
SortOrder = Literal["asc", "desc"]
