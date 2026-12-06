"""User and Role Pydantic schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator


class RoleRead(BaseModel):
    """Public role representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str


class UserRead(BaseModel):
    """Public user profile (never exposes password hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    email: EmailStr
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("role", mode="before")
    @classmethod
    def extract_role_name(cls, value):
        if hasattr(value, "name"):
            return value.name
        return value
