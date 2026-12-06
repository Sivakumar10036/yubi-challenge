"""Pydantic schemas for append-only AuditEvent retrieval and hash-chain verification."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditEventRead(BaseModel):
    """Immutable audit log entry representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sequence_number: int
    entity_type: str
    entity_id: UUID
    event_type: str
    actor_id: UUID | None
    actor_role: str | None
    previous_state: dict[str, Any] | None
    new_state: dict[str, Any] | None
    action_details: dict[str, Any]
    request_id: str | None
    previous_hash: str
    event_hash: str
    created_at: datetime


class AuditEventListResponse(BaseModel):
    """Paginated audit trail query response."""

    items: list[AuditEventRead]
    total: int
    page: int
    page_size: int
    total_pages: int


class AuditChainValidationResponse(BaseModel):
    """Tamper-evidence verification result over the audit event hash chain."""

    is_valid: bool
    total_events_checked: int
    first_sequence: int | None
    last_sequence: int | None
    broken_sequence_number: int | None = None
    failure_reason: str | None = None
