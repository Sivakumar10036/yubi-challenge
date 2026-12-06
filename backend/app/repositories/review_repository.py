"""Repository for Human Review Queue queries, optimistic updates, and ReviewAction history."""

from datetime import datetime
import math
from uuid import UUID

from sqlalchemy import asc, case, desc, func, or_, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.conversation import Conversation
from app.models.finding import Finding, FindingStatus
from app.models.policy_version import PolicyVersion
from app.models.review_action import ReviewAction

PENDING_REVIEW_STATUSES = (
    FindingStatus.DETECTED.value,
    FindingStatus.SUSPECTED.value,
    FindingStatus.REVIEW_REQUIRED.value,
    FindingStatus.UNDER_REVIEW.value,
)


class ReviewRepository:
    """Data-access layer for human review queue, optimistic transitions, and review history."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_finding_for_review(self, finding_id: UUID, *, lock_for_update: bool = False) -> Finding | None:
        stmt = (
            select(Finding)
            .options(
                selectinload(Finding.evidence_references),
                selectinload(Finding.review_actions).joinedload(ReviewAction.reviewer),
                joinedload(Finding.policy),
                joinedload(Finding.policy_version),
                joinedload(Finding.assigned_reviewer),
            )
            .where(Finding.id == finding_id)
        )
        if lock_for_update and self.db.bind is not None and self.db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_conversation_with_turns(self, conversation_id: UUID) -> Conversation | None:
        stmt = (
            select(Conversation)
            .options(selectinload(Conversation.turns))
            .where(Conversation.id == conversation_id)
        )
        return self.db.scalar(stmt)

    def list_review_queue(
        self,
        *,
        page: int,
        page_size: int,
        status: str | None = None,
        severity: str | None = None,
        category: str | None = None,
        detection_method: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        assigned_reviewer_id: UUID | None = None,
        unassigned_only: bool = False,
        restrict_to_reviewer_id: UUID | None = None,
        sort_by: str = "priority",
        sort_order: str = "desc",
    ) -> tuple[list[tuple[Finding, str]], int, int]:
        filters = []
        if status:
            filters.append(Finding.status == status.strip().lower())
        else:
            filters.append(Finding.status.in_(PENDING_REVIEW_STATUSES))

        if severity:
            filters.append(Finding.severity == severity.strip().lower())
        if category:
            filters.append(PolicyVersion.category == category.strip().lower())
        if detection_method:
            filters.append(func.lower(Finding.detection_method) == detection_method.strip().lower())
        if created_from is not None:
            filters.append(Finding.created_at >= created_from)
        if created_to is not None:
            filters.append(Finding.created_at <= created_to)
        if unassigned_only:
            filters.append(Finding.assigned_reviewer_id.is_(None))
        elif assigned_reviewer_id is not None:
            filters.append(Finding.assigned_reviewer_id == assigned_reviewer_id)

        if restrict_to_reviewer_id is not None:
            filters.append(
                or_(
                    Finding.assigned_reviewer_id.is_(None),
                    Finding.assigned_reviewer_id == restrict_to_reviewer_id,
                )
            )

        count_stmt = (
            select(func.count(Finding.id))
            .join(PolicyVersion, Finding.policy_version_id == PolicyVersion.id)
            .where(*filters)
        )
        total = int(self.db.scalar(count_stmt) or 0)
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        severity_rank = case(
            (Finding.severity == "critical", 4),
            (Finding.severity == "high", 3),
            (Finding.severity == "medium", 2),
            else_=1,
        )

        if sort_by == "age":
            order_expr = asc(Finding.created_at) if sort_order == "asc" else desc(Finding.created_at)
            order_clauses = [order_expr, Finding.id.asc()]
        else:
            priority_expr = asc(severity_rank) if sort_order == "asc" else desc(severity_rank)
            order_clauses = [priority_expr, Finding.created_at.asc(), Finding.id.asc()]

        stmt = (
            select(Finding, Conversation.external_conversation_id)
            .join(Conversation, Finding.conversation_id == Conversation.id)
            .join(PolicyVersion, Finding.policy_version_id == PolicyVersion.id)
            .options(
                joinedload(Finding.policy),
                joinedload(Finding.policy_version),
                joinedload(Finding.assigned_reviewer),
            )
            .where(*filters)
            .order_by(*order_clauses)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = [(row[0], row[1]) for row in self.db.execute(stmt).unique().all()]
        return rows, total, total_pages

    def optimistic_update_finding(
        self,
        *,
        finding_id: UUID,
        expected_version_lock: int,
        values: dict,
    ) -> bool:
        """Atomically update finding only when version_lock matches."""
        stmt = (
            update(Finding)
            .where(Finding.id == finding_id, Finding.version_lock == expected_version_lock)
            .values(**values, version_lock=expected_version_lock + 1)
        )
        result = self.db.execute(stmt)
        return result.rowcount == 1

    def add_review_action(self, action_obj: ReviewAction) -> ReviewAction:
        self.db.add(action_obj)
        self.db.flush()
        return action_obj
