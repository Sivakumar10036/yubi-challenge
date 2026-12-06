"""Repository for Finding and EvidenceReference queries."""

import math
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.finding import Finding


class FindingRepository:
    """Parameterized data-access layer for findings and evidence references."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, finding_id: UUID) -> Finding | None:
        stmt = (
            select(Finding)
            .options(
                selectinload(Finding.evidence_references),
                joinedload(Finding.policy),
                joinedload(Finding.policy_version),
            )
            .where(Finding.id == finding_id)
        )
        return self.db.scalar(stmt)

    def list_findings(
        self,
        *,
        page: int,
        page_size: int,
        conversation_id: UUID | None = None,
        policy_id: UUID | None = None,
        severity: str | None = None,
        status: str | None = None,
        rule_id: str | None = None,
        detection_method: str | None = None,
    ) -> tuple[list[Finding], int, int]:
        filters = []
        if conversation_id is not None:
            filters.append(Finding.conversation_id == conversation_id)
        if policy_id is not None:
            filters.append(Finding.policy_id == policy_id)
        if severity:
            filters.append(Finding.severity == severity.strip().lower())
        if status:
            filters.append(Finding.status == status.strip().lower())
        if rule_id:
            filters.append(Finding.rule_id == rule_id.strip())
        if detection_method:
            filters.append(func.lower(Finding.detection_method) == detection_method.strip().lower())

        count_stmt = select(func.count(Finding.id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        stmt = select(Finding).options(
            selectinload(Finding.evidence_references),
            joinedload(Finding.policy),
            joinedload(Finding.policy_version),
        )
        if filters:
            stmt = stmt.where(*filters)
        stmt = (
            stmt.order_by(Finding.created_at.desc(), Finding.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self.db.scalars(stmt).unique().all())
        return items, total, total_pages
