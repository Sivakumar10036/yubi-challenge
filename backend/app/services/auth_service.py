"""Authentication and user registration business logic."""

import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, AuthorizationError, ConflictError
from app.core.security import create_access_token, hash_password, verify_password
from app.models.role import RoleName
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.auth import TokenResponse, UserLoginRequest, UserRegisterRequest
from app.schemas.user import UserRead

logger = logging.getLogger("voxguard.auth")


class AuthService:
    """Handles user registration, credential validation, and JWT issuance."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = UserRepository(db)

    def register_user(
        self,
        payload: UserRegisterRequest,
        *,
        actor: User | None = None,
    ) -> UserRead:
        roles = self.users.ensure_default_roles()

        if payload.role == RoleName.ADMIN:
            admin_count = self.users.count_users_by_role(RoleName.ADMIN.value)
            is_actor_admin = actor is not None and actor.role.name == RoleName.ADMIN.value
            if admin_count > 0 and not is_actor_admin:
                raise AuthorizationError(
                    "Only an authenticated Admin can create additional Admin accounts.",
                    code="ADMIN_REGISTRATION_RESTRICTED",
                )

        if self.users.get_by_email(payload.email) is not None:
            raise ConflictError(
                "An account with this email already exists.",
                code="EMAIL_ALREADY_EXISTS",
            )

        role = roles[payload.role.value]
        hashed = hash_password(payload.password)

        try:
            user = self.users.create_user(
                full_name=payload.full_name,
                email=payload.email,
                hashed_password=hashed,
                role_id=role.id,
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError(
                "An account with this email already exists.",
                code="EMAIL_ALREADY_EXISTS",
            ) from exc

        logger.info("Registered user", extra={"user_id": str(user.id)})
        return UserRead.model_validate(user)

    def login_user(self, payload: UserLoginRequest) -> TokenResponse:
        user = self.users.get_by_email(payload.email)
        if user is None or not verify_password(payload.password, user.hashed_password):
            raise AuthenticationError("Invalid email or password.", code="INVALID_CREDENTIALS")

        if not user.is_active:
            raise AuthorizationError("User account is inactive.", code="INACTIVE_ACCOUNT")

        token, expires_in = create_access_token(
            user_id=user.id,
            email=user.email,
            role=user.role.name,
        )
        logger.info("User logged in", extra={"user_id": str(user.id)})
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
            user=UserRead.model_validate(user),
        )
