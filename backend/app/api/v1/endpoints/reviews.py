"""Human review queue, assignment, evidence inspection, and decision API endpoints."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.authentication import get_current_user, require_roles
from app.models.role import RoleName
from app.models.user import User
from app.schemas.review import (
    ReviewAssignRequest,
    ReviewContextRead,
    ReviewDecisionRequest,
    ReviewDecisionResponse,
    ReviewQueueResponse,
    ReviewReleaseRequest,
    ReviewReopenRequest,
    ReviewStartRequest,
)
from app.services.review_service import ReviewService

router = APIRouter(prefix="/reviews", tags=["Human Review"])


@router.get(
    "",
    response_model=ReviewQueueResponse,
    status_code=status.HTTP_200_OK,
    summary="List findings in the human review queue",
)
def list_review_queue(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    severity: str | None = Query(default=None, max_length=16),
    category: str | None = Query(default=None, max_length=64),
    detection_method: str | None = Query(default=None, max_length=32),
    created_from: datetime | None = Query(default=None),
    created_to: datetime | None = Query(default=None),
    assigned_to_me: bool = Query(default=False),
    unassigned_only: bool = Query(default=False),
    sort_by: Literal["priority", "age"] = Query(default="priority"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReviewQueueResponse:
    service = ReviewService(db)
    return service.list_queue(
        current_user=current_user,
        page=page,
        page_size=page_size,
        status=status_filter,
        severity=severity,
        category=category,
        detection_method=detection_method,
        created_from=created_from,
        created_to=created_to,
        assigned_to_me=assigned_to_me,
        unassigned_only=unassigned_only,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/{finding_id}",
    response_model=ReviewContextRead,
    status_code=status.HTTP_200_OK,
    summary="Retrieve full evidence inspection and review context for a finding",
)
def get_review_context(
    finding_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReviewContextRead:
    service = ReviewService(db)
    return service.get_review_context(finding_id, current_user=current_user)


@router.post(
    "/{finding_id}/assign",
    response_model=ReviewDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign or reassign a finding to an authorized reviewer (Admin only)",
)
def assign_finding(
    finding_id: UUID,
    payload: ReviewAssignRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReviewDecisionResponse:
    service = ReviewService(db)
    return service.assign_finding(
        finding_id,
        payload,
        current_user=current_user,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post(
    "/{finding_id}/release",
    response_model=ReviewDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Release an assigned finding back to the unassigned queue",
)
def release_finding(
    finding_id: UUID,
    request: Request,
    payload: ReviewReleaseRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReviewDecisionResponse:
    service = ReviewService(db)
    return service.release_finding(
        finding_id,
        payload or ReviewReleaseRequest(),
        current_user=current_user,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post(
    "/{finding_id}/start",
    response_model=ReviewDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Start human review on a finding (transitions to UNDER_REVIEW)",
)
def start_review(
    finding_id: UUID,
    request: Request,
    payload: ReviewStartRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReviewDecisionResponse:
    service = ReviewService(db)
    return service.start_review(
        finding_id,
        payload,
        current_user=current_user,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post(
    "/{finding_id}/decision",
    response_model=ReviewDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit human verification decision (VERIFY, MARK_FALSE_POSITIVE, DISMISS)",
)
def submit_review_decision(
    finding_id: UUID,
    payload: ReviewDecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReviewDecisionResponse:
    service = ReviewService(db)
    return service.submit_decision(
        finding_id,
        payload,
        current_user=current_user,
        request_id=getattr(request.state, "request_id", None),
    )


@router.post(
    "/{finding_id}/reopen",
    response_model=ReviewDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Reopen a closed finding back to REVIEW_REQUIRED with mandatory reason",
)
def reopen_finding(
    finding_id: UUID,
    payload: ReviewReopenRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.REVIEWER)),
) -> ReviewDecisionResponse:
    service = ReviewService(db)
    return service.reopen_finding(
        finding_id,
        payload,
        current_user=current_user,
        request_id=getattr(request.state, "request_id", None),
    )
