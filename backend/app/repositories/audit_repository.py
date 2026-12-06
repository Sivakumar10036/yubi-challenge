"""Append-only repository for AuditEvent persistence and retrieval."""

from datetime import datetime
import math
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent


class AuditRepository:
    """Strictly append-only repository for AuditEvent records (no update/delete methods)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_latest_event(self) -> AuditEvent | None:
        stmt = select(AuditEvent).order_by(AuditEvent.sequence_number.desc()).limit(1)
        if self.db.bind is not None and self.db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def append_event(self, event_obj: AuditEvent) -> AuditEvent:
        self.db.add(event_obj)
        self.db.flush()
        return event_obj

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
    ) -> tuple[list[AuditEvent], int, int]:
        filters = []
        if entity_type:
            filters.append(AuditEvent.entity_type == entity_type.strip().lower())
        if entity_id is not None:
            filters.append(AuditEvent.entity_id == entity_id)
        if event_type:
            filters.append(AuditEvent.event_type == event_type.strip().upper())
        if actor_id is not None:
            filters.append(AuditEvent.actor_id == actor_id)
        if created_from is not None:
            filters.append(AuditEvent.created_at >= created_from)
        if created_to is not None:
            filters.append(AuditEvent.created_at <= created_to)

        count_stmt = select(func.count(AuditEvent.id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        stmt = select(AuditEvent)
        if filters:
            stmt = stmt.where(*filters)
        stmt = (
            stmt.order_by(AuditEvent.sequence_number.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self.db.scalars(stmt).all())
        return items, total, total_pages

    def list_events_for_finding(self, finding_id: UUID) -> list[AuditEvent]:
        stmt = (
            select(AuditEvent)
            .where(AuditEvent.entity_type == "finding", AuditEvent.entity_id == finding_id)
            .order_by(AuditEvent.sequence_number.asc())
        )
        return list(self.db.scalars(stmt).all())

    def list_all_ordered(self) -> list[AuditEvent]:
        stmt = select(AuditEvent).order_by(AuditEvent.sequence_number.asc())
        return list(self.db.scalars(stmt).all())
