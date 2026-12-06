"""Append-only audit trail query and hash-chain validation API endpoints."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.dependencies.authentication import get_current_user, require_roles
from app.models.role import RoleName
from app.models.user import User
from app.repositories.review_repository import ReviewRepository
from app.schemas.audit import (
    AuditChainValidationResponse,
    AuditEventListResponse,
    AuditEventRead,
)
from app.services.audit_service import AuditService
from app.services.review_service import ReviewService

router = APIRouter(prefix="/audit", tags=["Audit Trail"])


@router.get(
    "/events",
    response_model=AuditEventListResponse,
    status_code=status.HTTP_200_OK,
    summary="List append-only audit events with pagination and filters",
)
def list_audit_events(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    entity_type: str | None = Query(default=None, max_length=64),
    entity_id: UUID | None = Query(default=None),
    event_type: str | None = Query(default=None, max_length=64),
    actor_id: UUID | None = Query(default=None),
    created_from: datetime | None = Query(default=None),
    created_to: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> AuditEventListResponse:
    service = AuditService(db)
    return service.list_events(
        page=page,
        page_size=page_size,
        entity_type=entity_type,
        entity_id=entity_id,
        event_type=event_type,
        actor_id=actor_id,
        created_from=created_from,
        created_to=created_to,
    )


@router.get(
    "/findings/{finding_id}",
    response_model=list[AuditEventRead],
    status_code=status.HTTP_200_OK,
    summary="Retrieve full chronological audit trail for a specific finding",
)
def get_finding_audit_history(
    finding_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AuditEventRead]:
    finding = ReviewRepository(db).get_finding_for_review(finding_id)
    if finding is None:
        raise ResourceNotFoundError(f"Finding '{finding_id}' was not found.", code="FINDING_NOT_FOUND")
    ReviewService(db)._ensure_reviewer_can_access_finding(finding, current_user)
    return AuditService(db).list_finding_events(finding_id)


@router.get(
    "/validate",
    response_model=AuditChainValidationResponse,
    status_code=status.HTTP_200_OK,
    summary="Validate SHA-256 tamper-evident hash chain across all audit events",
)
def validate_audit_chain(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> AuditChainValidationResponse:
    service = AuditService(db)
    return service.validate_hash_chain()
