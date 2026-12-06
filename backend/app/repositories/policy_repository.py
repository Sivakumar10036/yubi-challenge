"""Repository for Policy and immutable PolicyVersion persistence."""

import math
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.policy import Policy
from app.models.policy_version import PolicyVersion


class PolicyRepository:
    """Parameterized data-access layer for policies and immutable versions."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, policy_id: UUID) -> Policy | None:
        stmt = (
            select(Policy)
            .options(joinedload(Policy.current_version))
            .where(Policy.id == policy_id)
        )
        return self.db.scalar(stmt)

    def get_by_code(self, code: str) -> Policy | None:
        stmt = select(Policy).where(Policy.code == code.upper())
        return self.db.scalar(stmt)

    def list_policies(
        self,
        *,
        page: int,
        page_size: int,
        category: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> tuple[list[Policy], int, int]:
        filters = []
        if category:
            filters.append(Policy.category == category.strip().lower())
        if is_active is not None:
            filters.append(Policy.is_active == is_active)
        if search:
            term = f"%{search.strip()}%"
            filters.append((Policy.name.ilike(term)) | (Policy.code.ilike(term)))

        count_stmt = select(func.count(Policy.id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        stmt = select(Policy).options(joinedload(Policy.current_version))
        if filters:
            stmt = stmt.where(*filters)
        stmt = (
            stmt.order_by(Policy.created_at.desc(), Policy.code.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self.db.scalars(stmt).unique().all())
        return items, total, total_pages

    def list_active_policies(self, policy_ids: list[UUID] | None = None) -> list[Policy]:
        stmt = (
            select(Policy)
            .options(joinedload(Policy.current_version))
            .where(Policy.is_active.is_(True))
        )
        if policy_ids is not None:
            stmt = stmt.where(Policy.id.in_(policy_ids))
        stmt = stmt.order_by(Policy.code.asc())
        return list(self.db.scalars(stmt).unique().all())

    def create_policy_with_v1(
        self,
        *,
        code: str,
        name: str,
        description: str,
        category: str,
        default_severity: str,
        is_active: bool,
        rule_id: str,
        rule_configuration: dict[str, Any],
        config_checksum: str,
        created_by: UUID | None,
    ) -> Policy:
        policy = Policy(
            code=code,
            name=name,
            description=description,
            category=category,
            default_severity=default_severity,
            is_active=is_active,
            created_by=created_by,
        )
        self.db.add(policy)
        self.db.flush()

        version = PolicyVersion(
            policy_id=policy.id,
            version_number=1,
            name=name,
            description=description,
            category=category,
            severity=default_severity,
            rule_id=rule_id,
            rule_configuration=rule_configuration,
            config_checksum=config_checksum,
            created_by=created_by,
        )
        self.db.add(version)
        self.db.flush()

        policy.current_version_id = version.id
        self.db.flush()
        self.db.refresh(policy)
        return policy

    def get_max_version_number(self, policy_id: UUID) -> int:
        stmt = select(func.max(PolicyVersion.version_number)).where(PolicyVersion.policy_id == policy_id)
        return int(self.db.scalar(stmt) or 0)

    def append_new_version(
        self,
        *,
        policy: Policy,
        name: str,
        description: str,
        category: str,
        severity: str,
        rule_id: str,
        rule_configuration: dict[str, Any],
        config_checksum: str,
        is_active: bool,
        created_by: UUID | None,
    ) -> Policy:
        """Create an immutable PolicyVersion row without modifying any historical version."""
        next_version = self.get_max_version_number(policy.id) + 1
        version = PolicyVersion(
            policy_id=policy.id,
            version_number=next_version,
            name=name,
            description=description,
            category=category,
            severity=severity,
            rule_id=rule_id,
            rule_configuration=rule_configuration,
            config_checksum=config_checksum,
            created_by=created_by,
        )
        self.db.add(version)
        self.db.flush()

        policy.name = name
        policy.description = description
        policy.category = category
        policy.default_severity = severity
        policy.is_active = is_active
        policy.current_version_id = version.id
        self.db.flush()
        self.db.refresh(policy)
        return policy

    def list_versions(self, policy_id: UUID) -> list[PolicyVersion]:
        stmt = (
            select(PolicyVersion)
            .where(PolicyVersion.policy_id == policy_id)
            .order_by(PolicyVersion.version_number.desc())
        )
        return list(self.db.scalars(stmt).all())

    def get_version(self, policy_id: UUID, version_id: UUID) -> PolicyVersion | None:
        stmt = select(PolicyVersion).where(
            PolicyVersion.id == version_id,
            PolicyVersion.policy_id == policy_id,
        )
        return self.db.scalar(stmt)
