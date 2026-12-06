"""Policy management and immutable version history API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.authentication import get_current_user, require_roles
from app.models.role import RoleName
from app.models.user import User
from app.schemas.policy import (
    PolicyCreateRequest,
    PolicyListResponse,
    PolicyRead,
    PolicyUpdateRequest,
    PolicyVersionListResponse,
    PolicyVersionRead,
)
from app.services.policy_service import PolicyService

router = APIRouter(prefix="/policies", tags=["Policies"])


@router.post(
    "",
    response_model=PolicyRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new configurable compliance policy (version 1)",
)
def create_policy(
    payload: PolicyCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(RoleName.ADMIN)),
) -> PolicyRead:
    service = PolicyService(db)
    return service.create_policy(payload, actor_user_id=current_user.id)


@router.get(
    "",
    response_model=PolicyListResponse,
    status_code=status.HTTP_200_OK,
    summary="List policies with pagination and filtering",
)
def list_policies(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    category: str | None = Query(default=None, max_length=64),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=128),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> PolicyListResponse:
    service = PolicyService(db)
    return service.list_policies(
        page=page,
        page_size=page_size,
        category=category,
        is_active=is_active,
        search=search,
    )


@router.get(
    "/{policy_id}",
    response_model=PolicyRead,
    status_code=status.HTTP_200_OK,
    summary="Get policy details and current active version",
)
def get_policy(
    policy_id: UUID,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> PolicyRead:
    service = PolicyService(db)
    return service.get_policy(policy_id)


@router.put(
    "/{policy_id}",
    response_model=PolicyRead,
    status_code=status.HTTP_200_OK,
    summary="Update a policy by creating a new immutable version or toggling active state",
)
def update_policy(
    policy_id: UUID,
    payload: PolicyUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(RoleName.ADMIN)),
) -> PolicyRead:
    service = PolicyService(db)
    return service.update_policy(policy_id, payload, actor_user_id=current_user.id)


@router.get(
    "/{policy_id}/versions",
    response_model=PolicyVersionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List all immutable historical versions for a policy",
)
def list_policy_versions(
    policy_id: UUID,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> PolicyVersionListResponse:
    service = PolicyService(db)
    return service.list_versions(policy_id)


@router.get(
    "/{policy_id}/versions/{version_id}",
    response_model=PolicyVersionRead,
    status_code=status.HTTP_200_OK,
    summary="Get a specific historical policy version",
)
def get_policy_version(
    policy_id: UUID,
    version_id: UUID,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> PolicyVersionRead:
    service = PolicyService(db)
    return service.get_version(policy_id, version_id)
