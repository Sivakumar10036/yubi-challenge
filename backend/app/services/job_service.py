"""Background job scheduling, inspection, and failure recovery service."""

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.models.background_job import BackgroundJobRecord, BackgroundJobStatus
from app.models.conversation import Conversation, ConversationStatus
from app.repositories.job_repository import JobRepository
from app.schemas.job import BackgroundJobListResponse, BackgroundJobRead, JobRetryResponse
from app.workers.tasks import analyze_conversation_task

logger = logging.getLogger("voxguard.jobs")


class JobService:
    """Coordinates creation, dispatch, querying, and retry of background analysis jobs."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = JobRepository(db)

    def create_job_record_in_tx(
        self,
        *,
        conversation_id: UUID,
        idempotency_key: str,
        enable_ai: bool,
        policy_ids: list[UUID] | None = None,
        triggered_by: UUID | None = None,
    ) -> BackgroundJobRecord:
        existing = self.repo.get_by_idempotency_key(idempotency_key)
        if existing is not None:
            return existing

        settings = get_settings()
        job = BackgroundJobRecord(
            conversation_id=conversation_id,
            job_type="analyze_conversation",
            idempotency_key=idempotency_key,
            enable_ai=enable_ai,
            policy_ids_json=[str(pid) for pid in policy_ids] if policy_ids else None,
            status=BackgroundJobStatus.QUEUED.value,
            attempt_count=0,
            max_attempts=settings.CELERY_MAX_RETRIES,
            triggered_by=triggered_by,
        )
        self.db.add(job)
        self.db.flush()
        return job

    def dispatch_job(self, job: BackgroundJobRecord) -> BackgroundJobRecord:
        """Enqueue a persisted BackgroundJobRecord onto Celery, recording broker failures safely."""
        try:
            async_result = analyze_conversation_task.delay(str(job.id))
            # Refresh in case CELERY_TASK_ALWAYS_EAGER already completed the job synchronously
            self.db.expire_all()
            refreshed = self.repo.get_by_id(job.id)
            if refreshed is not None and not refreshed.celery_task_id:
                refreshed.celery_task_id = str(async_result.id)
                self.db.commit()
                self.db.refresh(refreshed)
            return refreshed or job
        except Exception as exc:
            logger.warning("Failed to dispatch job %s to Celery broker: %s", job.id, type(exc).__name__)
            refreshed = self.repo.get_by_id(job.id) or job
            if refreshed.status == BackgroundJobStatus.QUEUED.value:
                refreshed.status = BackgroundJobStatus.FAILED.value
                refreshed.last_error = f"BrokerDispatchError: {type(exc).__name__}: {str(exc)[:300]}"
                self.db.commit()
                self.db.refresh(refreshed)
            return refreshed

    def list_jobs(
        self,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        conversation_id: UUID | None = None,
    ) -> BackgroundJobListResponse:
        items, total, total_pages = self.repo.list_jobs(
            page=page,
            page_size=page_size,
            status=status,
            conversation_id=conversation_id,
        )
        return BackgroundJobListResponse(
            items=[BackgroundJobRead.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_job(self, job_id: UUID) -> BackgroundJobRead:
        job = self.repo.get_by_id(job_id)
        if job is None:
            raise ResourceNotFoundError(f"Background job '{job_id}' was not found.", code="JOB_NOT_FOUND")
        return BackgroundJobRead.model_validate(job)

    def retry_job(self, job_id: UUID) -> JobRetryResponse:
        job = self.repo.get_by_id(job_id)
        if job is None:
            raise ResourceNotFoundError(f"Background job '{job_id}' was not found.", code="JOB_NOT_FOUND")

        if job.status not in (
            BackgroundJobStatus.FAILED.value,
            BackgroundJobStatus.DEAD_LETTER.value,
        ):
            raise ConflictError(
                f"Only failed or dead-letter jobs can be retried (current status: '{job.status}').",
                code="JOB_NOT_RETRYABLE",
            )

        job.status = BackgroundJobStatus.QUEUED.value
        job.attempt_count = 0
        job.last_error = None
        job.next_retry_at = None
        job.completed_at = None
        job.celery_task_id = None

        conv = self.db.get(Conversation, job.conversation_id)
        if conv is not None:
            conv.status = ConversationStatus.QUEUED.value

        self.db.commit()
        dispatched = self.dispatch_job(job)
        return JobRetryResponse(
            job=BackgroundJobRead.model_validate(dispatched),
            message="Job re-queued for background analysis.",
        )
