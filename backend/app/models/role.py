"""Role ORM model."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime


class RoleName(StrEnum):
    """Canonical RBAC role names."""

    ADMIN = "admin"
    AUDITOR = "auditor"
    REVIEWER = "reviewer"


class Role(Base):
    """Authorization role assigned to users."""

    __tablename__ = "roles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    users: Mapped[list["User"]] = relationship(back_populates="role")  # noqa: F821
