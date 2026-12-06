"""Policy management and immutable versioning business logic."""

import hashlib
import json
import logging
from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.repositories.policy_repository import PolicyRepository
from app.rules.registry import rule_registry
from app.schemas.policy import (
    PolicyCreateRequest,
    PolicyListResponse,
    PolicyRead,
    PolicyUpdateRequest,
    PolicyVersionListResponse,
    PolicyVersionRead,
)

logger = logging.getLogger("voxguard.policies")


def compute_config_checksum(
    *,
    category: str,
    severity: str,
    rule_id: str,
    rule_configuration: dict[str, Any],
) -> str:
    """Compute a deterministic SHA-256 checksum for a policy version configuration."""
    payload = {
        "category": category,
        "severity": severity,
        "rule_id": rule_id,
        "rule_configuration": rule_configuration,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class PolicyService:
    """Manages configurable policies and their immutable version history."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = PolicyRepository(db)

    def create_policy(self, payload: PolicyCreateRequest, *, actor_user_id: UUID | None) -> PolicyRead:
        if self.repo.get_by_code(payload.code) is not None:
            raise ConflictError(
                f"Policy with code '{payload.code}' already exists.",
                code="POLICY_CODE_EXISTS",
            )

        normalized_config = rule_registry.validate_rule_config(
            payload.rule_id,
            payload.rule_configuration,
        )
        checksum = compute_config_checksum(
            category=payload.category.value,
            severity=payload.default_severity.value,
            rule_id=payload.rule_id,
            rule_configuration=normalized_config,
        )

        try:
            policy = self.repo.create_policy_with_v1(
                code=payload.code,
                name=payload.name,
                description=payload.description,
                category=payload.category.value,
                default_severity=payload.default_severity.value,
                is_active=payload.is_active,
                rule_id=payload.rule_id,
                rule_configuration=normalized_config,
                config_checksum=checksum,
                created_by=actor_user_id,
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError(
                f"Policy with code '{payload.code}' already exists.",
                code="POLICY_CODE_EXISTS",
            ) from exc

        logger.info("Created policy %s v1", policy.code, extra={"user_id": str(actor_user_id)})
        return PolicyRead.model_validate(policy)

    def list_policies(
        self,
        *,
        page: int,
        page_size: int,
        category: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> PolicyListResponse:
        items, total, total_pages = self.repo.list_policies(
            page=page,
            page_size=page_size,
            category=category,
            is_active=is_active,
            search=search,
        )
        return PolicyListResponse(
            items=[PolicyRead.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_policy(self, policy_id: UUID) -> PolicyRead:
        policy = self.repo.get_by_id(policy_id)
        if policy is None:
            raise ResourceNotFoundError(f"Policy '{policy_id}' was not found.", code="POLICY_NOT_FOUND")
        return PolicyRead.model_validate(policy)

    def update_policy(
        self,
        policy_id: UUID,
        payload: PolicyUpdateRequest,
        *,
        actor_user_id: UUID | None,
    ) -> PolicyRead:
        policy = self.repo.get_by_id(policy_id)
        if policy is None or policy.current_version is None:
            raise ResourceNotFoundError(f"Policy '{policy_id}' was not found.", code="POLICY_NOT_FOUND")

        current_ver = policy.current_version
        new_name = payload.name.strip() if payload.name is not None else policy.name
        new_desc = payload.description.strip() if payload.description is not None else policy.description
        new_category = payload.category.value if payload.category is not None else policy.category
        new_severity = (
            payload.default_severity.value
            if payload.default_severity is not None
            else policy.default_severity
        )
        new_rule_id = payload.rule_id.strip() if payload.rule_id is not None else current_ver.rule_id
        raw_config = (
            payload.rule_configuration
            if payload.rule_configuration is not None
            else dict(current_ver.rule_configuration)
        )
        new_is_active = payload.is_active if payload.is_active is not None else policy.is_active

        version_fields_sent = any(
            getattr(payload, field) is not None
            for field in (
                "name",
                "description",
                "category",
                "default_severity",
                "rule_id",
                "rule_configuration",
            )
        )

        if version_fields_sent:
            normalized_config = rule_registry.validate_rule_config(new_rule_id, raw_config)
            checksum = compute_config_checksum(
                category=new_category,
                severity=new_severity,
                rule_id=new_rule_id,
                rule_configuration=normalized_config,
            )
            updated_policy = self.repo.append_new_version(
                policy=policy,
                name=new_name,
                description=new_desc,
                category=new_category,
                severity=new_severity,
                rule_id=new_rule_id,
                rule_configuration=normalized_config,
                config_checksum=checksum,
                is_active=new_is_active,
                created_by=actor_user_id,
            )
        else:
            # Pure activation/deactivation toggle preserves all existing immutable versions intact.
            policy.is_active = new_is_active
            self.db.flush()
            self.db.refresh(policy)
            updated_policy = policy

        self.db.commit()
        logger.info("Updated policy %s", updated_policy.code, extra={"user_id": str(actor_user_id)})
        return PolicyRead.model_validate(updated_policy)

    def list_versions(self, policy_id: UUID) -> PolicyVersionListResponse:
        policy = self.repo.get_by_id(policy_id)
        if policy is None:
            raise ResourceNotFoundError(f"Policy '{policy_id}' was not found.", code="POLICY_NOT_FOUND")
        versions = self.repo.list_versions(policy_id)
        return PolicyVersionListResponse(
            policy_id=policy_id,
            items=[PolicyVersionRead.model_validate(v) for v in versions],
        )

    def get_version(self, policy_id: UUID, version_id: UUID) -> PolicyVersionRead:
        version = self.repo.get_version(policy_id, version_id)
        if version is None:
            raise ResourceNotFoundError(
                f"Policy version '{version_id}' for policy '{policy_id}' was not found.",
                code="POLICY_VERSION_NOT_FOUND",
            )
        return PolicyVersionRead.model_validate(version)
