"""FastAPI authentication and role-based authorization dependencies."""

from collections.abc import Callable
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.redis_client import is_token_revoked
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.role import RoleName
from app.models.user import User
from app.repositories.user_repository import UserRepository

bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_user_from_credentials(
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
) -> User | None:
    if credentials is None:
        return None
    if credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Invalid authentication scheme.", code="INVALID_AUTH_SCHEME")

    payload = decode_access_token(credentials.credentials)
    if is_token_revoked(payload.get("jti")):
        raise AuthenticationError("Authentication token has been revoked.", code="TOKEN_REVOKED")
    raw_user_id = payload.get("sub")
    try:
        user_id = UUID(str(raw_user_id))
    except ValueError as exc:
        raise AuthenticationError("Malformed subject claim in token.", code="INVALID_TOKEN") from exc

    user = UserRepository(db).get_by_id(user_id)
    if user is None:
        raise AuthenticationError("Authenticated user no longer exists.", code="USER_NOT_FOUND")
    if not user.is_active:
        raise AuthorizationError("User account is inactive.", code="INACTIVE_ACCOUNT")
    return user


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Resolve authenticated user when Bearer token is present, otherwise None."""
    return _resolve_user_from_credentials(credentials, db)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Require a valid active authenticated user."""
    user = _resolve_user_from_credentials(credentials, db)
    if user is None:
        raise AuthenticationError("Authentication credentials were not provided.", code="NOT_AUTHENTICATED")
    return user


def require_roles(*allowed_roles: RoleName) -> Callable[[User], User]:
    """Build a FastAPI dependency enforcing role-based access control."""
    allowed_values = {role.value for role in allowed_roles}

    def _role_guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role is None or current_user.role.name not in allowed_values:
            raise AuthorizationError(
                "You do not have permission to perform this action.",
                code="INSUFFICIENT_ROLE",
            )
        return current_user

    return _role_guard
