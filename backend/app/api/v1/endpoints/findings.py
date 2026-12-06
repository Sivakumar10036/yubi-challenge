"""Findings and evidence reference query API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.authentication import get_current_user
from app.models.user import User
from app.schemas.finding import FindingListResponse, FindingRead
from app.services.finding_service import FindingService

router = APIRouter(prefix="/findings", tags=["Findings"])


@router.get(
    "",
    response_model=FindingListResponse,
    status_code=status.HTTP_200_OK,
    summary="List policy findings with pagination and filters",
)
def list_findings(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    conversation_id: UUID | None = Query(default=None),
    policy_id: UUID | None = Query(default=None),
    severity: str | None = Query(default=None, max_length=16),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    rule_id: str | None = Query(default=None, max_length=64),
    detection_method: str | None = Query(default=None, max_length=32),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> FindingListResponse:
    service = FindingService(db)
    return service.list_findings(
        page=page,
        page_size=page_size,
        conversation_id=conversation_id,
        policy_id=policy_id,
        severity=severity,
        status=status_filter,
        rule_id=rule_id,
        detection_method=detection_method,
    )


@router.get(
    "/{finding_id}",
    response_model=FindingRead,
    status_code=status.HTTP_200_OK,
    summary="Get detailed finding with pinned policy version and evidence references",
)
def get_finding(
    finding_id: UUID,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> FindingRead:
    service = FindingService(db)
    return service.get_finding(finding_id)
