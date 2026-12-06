"""Background job inspection and retry API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.authentication import require_roles
from app.models.role import RoleName
from app.models.user import User
from app.schemas.job import BackgroundJobListResponse, BackgroundJobRead, JobRetryResponse
from app.services.job_service import JobService

router = APIRouter(prefix="/jobs", tags=["Background Jobs"])


@router.get(
    "",
    response_model=BackgroundJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="List queued, running, completed, and failed background jobs",
)
def list_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    conversation_id: UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> BackgroundJobListResponse:
    return JobService(db).list_jobs(
        page=page,
        page_size=page_size,
        status=status_filter,
        conversation_id=conversation_id,
    )


@router.get(
    "/{job_id}",
    response_model=BackgroundJobRead,
    status_code=status.HTTP_200_OK,
    summary="Get background job execution details",
)
def get_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> BackgroundJobRead:
    return JobService(db).get_job(job_id)


@router.post(
    "/{job_id}/retry",
    response_model=JobRetryResponse,
    status_code=status.HTTP_200_OK,
    summary="Recover and re-queue a failed or dead-letter background job",
)
def retry_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> JobRetryResponse:
    return JobService(db).retry_job(job_id)
