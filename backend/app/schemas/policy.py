"""Pydantic schemas for Policy and PolicyVersion APIs."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.policy import PolicyCategory, SeverityLevel


class PolicyVersionRead(BaseModel):
    """Immutable historical policy version representation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    policy_id: UUID
    version_number: int
    name: str
    description: str
    category: str
    severity: str
    rule_id: str
    rule_configuration: dict[str, Any]
    config_checksum: str
    created_by: UUID | None
    created_at: datetime


class PolicyCreateRequest(BaseModel):
    """Payload to create a new configurable policy and its v1 version."""

    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=150)
    description: str = Field(..., min_length=5, max_length=2000)
    category: PolicyCategory
    default_severity: SeverityLevel
    rule_id: str = Field(..., min_length=2, max_length=64)
    rule_configuration: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        cleaned = value.strip().upper().replace(" ", "_")
        if not cleaned or not all(ch.isalnum() or ch in ("_", "-") for ch in cleaned):
            raise ValueError("Policy code must contain only alphanumeric characters, underscores, or hyphens.")
        return cleaned

    @field_validator("name", "description", "rule_id")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty or whitespace-only.")
        return cleaned

    @field_validator("category", "default_severity", mode="before")
    @classmethod
    def normalize_enum(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class PolicyUpdateRequest(BaseModel):
    """Payload to update a policy (creates a new immutable PolicyVersion when config/metadata changes)."""

    name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = Field(default=None, min_length=5, max_length=2000)
    category: PolicyCategory | None = None
    default_severity: SeverityLevel | None = None
    rule_id: str | None = Field(default=None, min_length=2, max_length=64)
    rule_configuration: dict[str, Any] | None = None
    is_active: bool | None = None

    @field_validator("category", "default_severity", mode="before")
    @classmethod
    def normalize_enum(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "PolicyUpdateRequest":
        if all(
            getattr(self, field) is None
            for field in (
                "name",
                "description",
                "category",
                "default_severity",
                "rule_id",
                "rule_configuration",
                "is_active",
            )
        ):
            raise ValueError("At least one updatable field must be provided.")
        return self


class PolicyRead(BaseModel):
    """Policy summary with active current version."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    description: str
    category: str
    default_severity: str
    is_active: bool
    current_version_id: UUID | None
    current_version: PolicyVersionRead | None
    created_at: datetime
    updated_at: datetime


class PolicyListResponse(BaseModel):
    """Paginated policy listing."""

    items: list[PolicyRead]
    total: int
    page: int
    page_size: int
    total_pages: int


class PolicyVersionListResponse(BaseModel):
    """All immutable versions for a policy."""

    policy_id: UUID
    items: list[PolicyVersionRead]
