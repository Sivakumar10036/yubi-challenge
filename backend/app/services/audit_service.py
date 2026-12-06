"""Append-only AuditService with SHA-256 hash-chain generation and verification."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import threading
from typing import Any, Iterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent
from app.repositories.audit_repository import AuditRepository
from app.schemas.audit import AuditChainValidationResponse, AuditEventListResponse, AuditEventRead

GENESIS_HASH = "GENESIS"
_SQLITE_AUDIT_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_REGISTRY_GUARD = threading.Lock()


def _get_sqlite_lock(db: Session) -> threading.RLock:
    url = str(db.bind.url) if db.bind is not None else "default"
    with _LOCKS_REGISTRY_GUARD:
        if url not in _SQLITE_AUDIT_LOCKS:
            _SQLITE_AUDIT_LOCKS[url] = threading.RLock()
        return _SQLITE_AUDIT_LOCKS[url]


@contextmanager
def audit_chain_write_guard(db: Session) -> Iterator[None]:
    """Serialize audit-chain sequence allocation across concurrent workers/threads."""
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(7391001)"))
        yield
        return

    lock = _get_sqlite_lock(db)
    with lock:
        yield


def compute_audit_event_hash(
    *,
    sequence_number: int,
    entity_type: str,
    entity_id: UUID,
    event_type: str,
    actor_id: UUID | None,
    actor_role: str | None,
    previous_state: dict[str, Any] | None,
    new_state: dict[str, Any] | None,
    action_details: dict[str, Any],
    request_id: str | None,
    created_at: datetime,
    previous_hash: str,
) -> str:
    """Compute canonical SHA-256 digest linking each audit event to the preceding event."""
    ts = (
        created_at.replace(tzinfo=timezone.utc)
        if created_at.tzinfo is None
        else created_at.astimezone(timezone.utc)
    )
    canonical = {
        "sequence_number": sequence_number,
        "entity_type": entity_type,
        "entity_id": str(entity_id),
        "event_type": event_type,
        "actor_id": str(actor_id) if actor_id is not None else None,
        "actor_role": actor_role,
        "previous_state": previous_state,
        "new_state": new_state,
        "action_details": action_details,
        "request_id": request_id,
        "created_at": ts.isoformat(),
        "previous_hash": previous_hash,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class AuditService:
    """Appends immutable hash-chained audit events and verifies chain integrity."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = AuditRepository(db)

    def record_event_in_tx(
        self,
        *,
        entity_type: str,
        entity_id: UUID,
        event_type: str,
        actor_id: UUID | None,
        actor_role: str | None,
        previous_state: dict[str, Any] | None,
        new_state: dict[str, Any] | None,
        action_details: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> AuditEvent:
        """Append a hash-chained AuditEvent inside the caller's open DB transaction."""
        details = dict(action_details or {})
        now = datetime.now(timezone.utc)
        latest = self.repo.get_latest_event()
        next_seq = (latest.sequence_number + 1) if latest is not None else 1
        prev_hash = latest.event_hash if latest is not None else GENESIS_HASH

        event_hash = compute_audit_event_hash(
            sequence_number=next_seq,
            entity_type=entity_type.lower(),
            entity_id=entity_id,
            event_type=event_type.upper(),
            actor_id=actor_id,
            actor_role=actor_role,
            previous_state=previous_state,
            new_state=new_state,
            action_details=details,
            request_id=request_id,
            created_at=now,
            previous_hash=prev_hash,
        )
        event_obj = AuditEvent(
            sequence_number=next_seq,
            entity_type=entity_type.lower(),
            entity_id=entity_id,
            event_type=event_type.upper(),
            actor_id=actor_id,
            actor_role=actor_role,
            previous_state=previous_state,
            new_state=new_state,
            action_details=details,
            request_id=request_id,
            previous_hash=prev_hash,
            event_hash=event_hash,
            created_at=now,
        )
        return self.repo.append_event(event_obj)

    def list_events(
        self,
        *,
        page: int,
        page_size: int,
        entity_type: str | None = None,
        entity_id: UUID | None = None,
        event_type: str | None = None,
        actor_id: UUID | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> AuditEventListResponse:
        items, total, total_pages = self.repo.list_events(
            page=page,
            page_size=page_size,
            entity_type=entity_type,
            entity_id=entity_id,
            event_type=event_type,
            actor_id=actor_id,
            created_from=created_from,
            created_to=created_to,
        )
        return AuditEventListResponse(
            items=[AuditEventRead.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def list_finding_events(self, finding_id: UUID) -> list[AuditEventRead]:
        events = self.repo.list_events_for_finding(finding_id)
        return [AuditEventRead.model_validate(item) for item in events]

    def validate_hash_chain(self) -> AuditChainValidationResponse:
        events = self.repo.list_all_ordered()
        if not events:
            return AuditChainValidationResponse(
                is_valid=True,
                total_events_checked=0,
                first_sequence=None,
                last_sequence=None,
            )

        expected_seq = 1
        expected_prev_hash = GENESIS_HASH

        for ev in events:
            if ev.sequence_number != expected_seq:
                return AuditChainValidationResponse(
                    is_valid=False,
                    total_events_checked=len(events),
                    first_sequence=events[0].sequence_number,
                    last_sequence=events[-1].sequence_number,
                    broken_sequence_number=ev.sequence_number,
                    failure_reason=(
                        f"Missing or out-of-order sequence number: expected {expected_seq}, "
                        f"found {ev.sequence_number}."
                    ),
                )

            if ev.previous_hash != expected_prev_hash:
                return AuditChainValidationResponse(
                    is_valid=False,
                    total_events_checked=len(events),
                    first_sequence=events[0].sequence_number,
                    last_sequence=events[-1].sequence_number,
                    broken_sequence_number=ev.sequence_number,
                    failure_reason=f"Broken previous_hash link at sequence {ev.sequence_number}.",
                )

            recomputed = compute_audit_event_hash(
                sequence_number=ev.sequence_number,
                entity_type=ev.entity_type,
                entity_id=ev.entity_id,
                event_type=ev.event_type,
                actor_id=ev.actor_id,
                actor_role=ev.actor_role,
                previous_state=ev.previous_state,
                new_state=ev.new_state,
                action_details=ev.action_details,
                request_id=ev.request_id,
                created_at=ev.created_at,
                previous_hash=ev.previous_hash,
            )
            if ev.event_hash != recomputed:
                return AuditChainValidationResponse(
                    is_valid=False,
                    total_events_checked=len(events),
                    first_sequence=events[0].sequence_number,
                    last_sequence=events[-1].sequence_number,
                    broken_sequence_number=ev.sequence_number,
                    failure_reason=f"Tampered payload or hash mismatch at sequence {ev.sequence_number}.",
                )

            expected_seq += 1
            expected_prev_hash = ev.event_hash

        return AuditChainValidationResponse(
            is_valid=True,
            total_events_checked=len(events),
            first_sequence=events[0].sequence_number,
            last_sequence=events[-1].sequence_number,
        )
