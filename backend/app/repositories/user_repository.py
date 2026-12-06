"""Repository for Role and User persistence."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.role import Role, RoleName
from app.models.user import User

DEFAULT_ROLE_DESCRIPTIONS: dict[RoleName, str] = {
    RoleName.ADMIN: "Platform administrator with user, policy, ingestion, and review access.",
    RoleName.AUDITOR: "Compliance auditor who can ingest conversations and inspect findings/analytics.",
    RoleName.REVIEWER: "Human reviewer who inspects escalated findings and records verification decisions.",
}


class UserRepository:
    """Data-access layer for users and roles."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: UUID) -> User | None:
        stmt = select(User).where(User.id == user_id)
        return self.db.scalar(stmt)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email.lower())
        return self.db.scalar(stmt)

    def get_role_by_name(self, role_name: str) -> Role | None:
        stmt = select(Role).where(Role.name == role_name.lower())
        return self.db.scalar(stmt)

    def ensure_default_roles(self) -> dict[str, Role]:
        """Ensure admin, auditor, and reviewer roles exist in the database."""
        existing = {role.name: role for role in self.db.scalars(select(Role)).all()}
        created = False
        for role_enum, desc in DEFAULT_ROLE_DESCRIPTIONS.items():
            if role_enum.value not in existing:
                role = Role(name=role_enum.value, description=desc)
                self.db.add(role)
                existing[role_enum.value] = role
                created = True
        if created:
            self.db.flush()
        return existing

    def count_users_by_role(self, role_name: str) -> int:
        stmt = (
            select(func.count(User.id))
            .join(Role, User.role_id == Role.id)
            .where(Role.name == role_name.lower())
        )
        return int(self.db.scalar(stmt) or 0)

    def create_user(
        self,
        *,
        full_name: str,
        email: str,
        hashed_password: str,
        role_id: UUID,
        is_active: bool = True,
    ) -> User:
        user = User(
            full_name=full_name,
            email=email.lower(),
            hashed_password=hashed_password,
            role_id=role_id,
            is_active=is_active,
        )
        self.db.add(user)
        self.db.flush()
        self.db.refresh(user)
        return user
