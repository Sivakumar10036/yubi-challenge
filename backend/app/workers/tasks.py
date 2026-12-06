"""Celery background tasks with idempotency, controlled exponential backoff, and DLQ handling."""

from datetime import datetime, timedelta, timezone
import logging
from uuid import UUID

from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy.orm import Session, sessionmaker

from app.ai.services.semantic_analysis_service import SemanticAnalysisService
from app.core.metrics import (
    AI_ANALYSIS_LATENCY_MS,
    BACKGROUND_JOBS_TOTAL,
    DETERMINISTIC_LATENCY_MS,
    FINDINGS_GENERATED_TOTAL,
)
from app.db.session import SessionLocal
from app.models.background_job import BackgroundJobRecord, BackgroundJobStatus
from app.models.conversation import Conversation, ConversationStatus
from app.repositories.job_repository import JobRepository
from app.workers.celery_app import celery_app

logger = logging.getLogger("voxguard.workers.tasks")


def _compute_backoff_seconds(attempt_count: int) -> int:
    return min(60, 2 ** max(1, attempt_count))


def execute_analysis_job(
    job_id: UUID,
    *,
    session_factory: sessionmaker[Session] = SessionLocal,
    chat_model: BaseChatModel | None = None,
    analysis_service_cls=SemanticAnalysisService,
) -> dict:
    """Execute one BackgroundJobRecord idempotently with retry/dead-letter state tracking."""
    db = session_factory()
    try:
        repo = JobRepository(db)
        job = repo.get_by_id(job_id)
        if job is None:
            logger.warning("Background job %s not found; ignoring duplicate/orphan delivery.", job_id)
            return {"status": "missing", "job_id": str(job_id)}

        # Duplicate delivery / already completed idempotency guard
        if job.status == BackgroundJobStatus.COMPLETED.value:
            return {
                "status": "already_completed",
                "job_id": str(job.id),
                "analysis_run_id": str(job.analysis_run_id) if job.analysis_run_id else None,
            }

        now = datetime.now(timezone.utc)
        job.status = BackgroundJobStatus.RUNNING.value
        job.attempt_count += 1
        job.started_at = job.started_at or now
        job.next_retry_at = None

        conv = db.get(Conversation, job.conversation_id)
        if conv is not None:
            conv.status = ConversationStatus.PROCESSING.value
        db.commit()

        policy_ids = [UUID(pid) for pid in job.policy_ids_json] if job.policy_ids_json else None
        try:
            service = analysis_service_cls(db, chat_model=chat_model)
            result = service.analyze_conversation(
                job.conversation_id,
                policy_ids=policy_ids,
                enable_ai=job.enable_ai,
                actor_user_id=job.triggered_by,
            )
            # Re-fetch job cleanly in case analyze_conversation committed/rolled back
            job = repo.get_by_id(job_id)
            assert job is not None
            job.status = BackgroundJobStatus.COMPLETED.value
            job.analysis_run_id = result.analysis_run_id
            job.last_error = None
            job.completed_at = datetime.now(timezone.utc)
            db.commit()

            DETERMINISTIC_LATENCY_MS.observe(result.deterministic_latency_ms)
            if result.ai_status == "completed":
                AI_ANALYSIS_LATENCY_MS.observe(result.ai_latency_ms)
            for finding in [*result.deterministic_findings, *result.ai_findings]:
                FINDINGS_GENERATED_TOTAL.labels(
                    detection_method=finding.detection_method,
                    severity=finding.severity,
                ).inc()
            BACKGROUND_JOBS_TOTAL.labels(status=BackgroundJobStatus.COMPLETED.value).inc()

            return {
                "status": BackgroundJobStatus.COMPLETED.value,
                "job_id": str(job.id),
                "analysis_run_id": str(result.analysis_run_id),
                "findings_count": result.findings_count,
            }

        except Exception as exc:
            db.rollback()
            job = repo.get_by_id(job_id)
            if job is None:
                raise
            err_msg = f"{type(exc).__name__}: {str(exc)[:500]}"
            job.last_error = err_msg

            if job.attempt_count < job.max_attempts:
                backoff = _compute_backoff_seconds(job.attempt_count)
                job.status = BackgroundJobStatus.RETRYING.value
                job.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=backoff)
                db.commit()
                BACKGROUND_JOBS_TOTAL.labels(status=BackgroundJobStatus.RETRYING.value).inc()
                return {
                    "status": BackgroundJobStatus.RETRYING.value,
                    "job_id": str(job.id),
                    "retry_in_seconds": backoff,
                    "error": err_msg,
                }

            # Exhausted retries -> dead_letter and visible failed conversation state
            job.status = BackgroundJobStatus.DEAD_LETTER.value
            job.completed_at = datetime.now(timezone.utc)
            conv = db.get(Conversation, job.conversation_id)
            if conv is not None:
                conv.status = ConversationStatus.FAILED.value
            db.commit()
            BACKGROUND_JOBS_TOTAL.labels(status=BackgroundJobStatus.DEAD_LETTER.value).inc()
            logger.error("Job %s moved to dead_letter after %s attempts", job.id, job.attempt_count)
            return {
                "status": BackgroundJobStatus.DEAD_LETTER.value,
                "job_id": str(job.id),
                "error": err_msg,
            }
    finally:
        db.close()


@celery_app.task(bind=True, name="voxguard.analyze_conversation")
def analyze_conversation_task(self, job_id: str) -> dict:
    """Celery entrypoint delegating to idempotent job executor with controlled backoff."""
    outcome = execute_analysis_job(UUID(job_id))
    if outcome.get("status") == BackgroundJobStatus.RETRYING.value:
        countdown = int(outcome.get("retry_in_seconds", 2))
        raise self.retry(
            exc=RuntimeError(outcome.get("error", "Retryable analysis error")),
            countdown=countdown,
            max_retries=10,
        )
    return outcome
