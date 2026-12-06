"""BackgroundJobRecord ORM model tracking Celery worker tasks and retries."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONBVariant, UTCDateTime


class BackgroundJobStatus(StrEnum):
    """Lifecycle states of an asynchronous analysis job."""

    QUEUED = "queued"
    RUNNING = "running"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"


class BackgroundJobRecord(Base):
    """Persistent state, retry count, and failure visibility for Celery jobs."""

    __tablename__ = "background_job_records"
    __table_args__ = (
        Index("ix_bg_jobs_status_enqueued", "status", "enqueued_at"),
        Index("ix_bg_jobs_conv_enqueued", "conversation_id", "enqueued_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    celery_task_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analysis_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("analysis_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    job_type: Mapped[str] = mapped_column(String(32), nullable=False, default="analyze_conversation")
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    enable_ai: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    policy_ids_json: Mapped[list[str] | None] = mapped_column(JSONBVariant, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=BackgroundJobStatus.QUEUED.value, index=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    enqueued_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
