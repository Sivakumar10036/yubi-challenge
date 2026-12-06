"""Pydantic schemas for background job inspection and recovery."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class BackgroundJobRead(BaseModel):
    """Serialized background analysis job record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    celery_task_id: str | None
    conversation_id: UUID
    analysis_run_id: UUID | None
    job_type: str
    idempotency_key: str
    enable_ai: bool
    status: str
    attempt_count: int
    max_attempts: int
    last_error: str | None
    next_retry_at: datetime | None
    enqueued_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class BackgroundJobListResponse(BaseModel):
    """Paginated background job list."""

    items: list[BackgroundJobRead]
    total: int
    page: int
    page_size: int
    total_pages: int


class JobRetryResponse(BaseModel):
    """Response returned after re-queueing a failed or dead-letter job."""

    job: BackgroundJobRead
    message: str
