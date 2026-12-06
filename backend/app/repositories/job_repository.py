"""Repository for BackgroundJobRecord persistence and queue queries."""

import math
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.background_job import BackgroundJobRecord


class JobRepository:
    """Data-access layer for background Celery job records."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, job_id: UUID) -> BackgroundJobRecord | None:
        return self.db.scalar(select(BackgroundJobRecord).where(BackgroundJobRecord.id == job_id))

    def get_by_idempotency_key(self, idempotency_key: str) -> BackgroundJobRecord | None:
        return self.db.scalar(
            select(BackgroundJobRecord).where(BackgroundJobRecord.idempotency_key == idempotency_key)
        )

    def get_latest_for_conversation(self, conversation_id: UUID) -> BackgroundJobRecord | None:
        stmt = (
            select(BackgroundJobRecord)
            .where(BackgroundJobRecord.conversation_id == conversation_id)
            .order_by(BackgroundJobRecord.enqueued_at.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def list_jobs(
        self,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        conversation_id: UUID | None = None,
    ) -> tuple[list[BackgroundJobRecord], int, int]:
        filters = []
        if status:
            filters.append(BackgroundJobRecord.status == status.strip().lower())
        if conversation_id is not None:
            filters.append(BackgroundJobRecord.conversation_id == conversation_id)

        count_stmt = select(func.count(BackgroundJobRecord.id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        stmt = select(BackgroundJobRecord)
        if filters:
            stmt = stmt.where(*filters)
        stmt = (
            stmt.order_by(BackgroundJobRecord.enqueued_at.desc(), BackgroundJobRecord.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self.db.scalars(stmt).all())
        return items, total, total_pages
