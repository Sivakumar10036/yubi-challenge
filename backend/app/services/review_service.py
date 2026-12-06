"""Human review queue, evidence inspection, decisions, and concurrency control service."""

from datetime import datetime, timezone
import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import (
    AuthorizationError,
    ConflictError,
    DomainValidationError,
    ResourceNotFoundError,
)
from app.models.audit_event import AuditEventType
from app.models.finding import Finding, FindingStatus
from app.models.review_action import ReviewAction, ReviewActionType
from app.models.role import RoleName
from app.models.user import User
from app.repositories.review_repository import ReviewRepository
from app.repositories.user_repository import UserRepository
from app.schemas.finding import EvidenceReferenceRead
from app.schemas.review import (
    ReviewActionRead,
    ReviewAssignRequest,
    ReviewContextRead,
    ReviewDecisionRequest,
    ReviewDecisionResponse,
    ReviewDecisionType,
    ReviewPolicyContextRead,
    ReviewQueueItemRead,
    ReviewQueueResponse,
    ReviewReleaseRequest,
    ReviewReopenRequest,
    ReviewStartRequest,
    ReviewTurnContextRead,
)
from app.services.audit_service import AuditService, audit_chain_write_guard
from app.services.finding_lifecycle import TERMINAL_DECISION_STATUSES, validate_status_transition

logger = logging.getLogger("voxguard.reviews")


def _finding_state_snapshot(finding: Finding) -> dict:
    return {
        "status": finding.status,
        "assigned_reviewer_id": str(finding.assigned_reviewer_id) if finding.assigned_reviewer_id else None,
        "version_lock": finding.version_lock,
    }


class ReviewService:
    """Coordinates human review queue, assignment, evidence validation, and atomic decisions."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = ReviewRepository(db)
        self.users = UserRepository(db)
        self.audit = AuditService(db)

    def _record_rejected_security_event(
        self,
        *,
        finding_id: UUID,
        actor: User,
        action: str,
        reason: str,
        request_id: str | None,
    ) -> None:
        """Record a security audit event after rolling back any rejected operation."""
        try:
            self.db.rollback()
            with audit_chain_write_guard(self.db):
                self.audit.record_event_in_tx(
                    entity_type="finding",
                    entity_id=finding_id,
                    event_type=AuditEventType.REVIEW_ACTION_REJECTED.value,
                    actor_id=actor.id,
                    actor_role=actor.role.name if actor.role else None,
                    previous_state=None,
                    new_state=None,
                    action_details={"attempted_action": action, "rejection_reason": reason},
                    request_id=request_id,
                )
                self.db.commit()
        except Exception:
            self.db.rollback()

    def _ensure_reviewer_can_access_finding(self, finding: Finding, actor: User) -> None:
        role_name = actor.role.name if actor.role else ""
        if role_name in (RoleName.ADMIN.value, RoleName.AUDITOR.value):
            return
        if finding.assigned_reviewer_id is not None and finding.assigned_reviewer_id != actor.id:
            raise AuthorizationError(
                "This finding is assigned to another reviewer.",
                code="REVIEW_ASSIGNED_TO_OTHER",
            )

    def _validate_evidence_and_policy_before_verify(self, finding: Finding) -> None:
        if finding.policy_version is None or finding.policy_version.policy_id != finding.policy_id:
            raise DomainValidationError(
                "Finding does not reference a valid policy version.",
                code="INVALID_POLICY_VERSION_REFERENCE",
            )
        if not finding.evidence_references:
            raise DomainValidationError(
                "Cannot verify a finding without supporting evidence references.",
                code="MISSING_EVIDENCE_REFERENCE",
            )
        conversation = self.repo.get_conversation_with_turns(finding.conversation_id)
        if conversation is None:
            raise DomainValidationError(
                "Finding conversation no longer exists.",
                code="INVALID_CONVERSATION_REFERENCE",
            )
        valid_turn_ids = {t.id for t in conversation.turns}
        for ev in finding.evidence_references:
            if ev.conversation_id != finding.conversation_id or ev.conversation_turn_id not in valid_turn_ids:
                raise DomainValidationError(
                    "Evidence reference does not belong to the finding's conversation.",
                    code="CROSS_CONVERSATION_EVIDENCE",
                )

    def list_queue(
        self,
        *,
        current_user: User,
        page: int,
        page_size: int,
        status: str | None = None,
        severity: str | None = None,
        category: str | None = None,
        detection_method: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        assigned_to_me: bool = False,
        unassigned_only: bool = False,
        sort_by: str = "priority",
        sort_order: str = "desc",
    ) -> ReviewQueueResponse:
        role_name = current_user.role.name if current_user.role else ""
        restrict_reviewer = current_user.id if role_name == RoleName.REVIEWER.value else None
        assigned_filter = current_user.id if assigned_to_me else None

        rows, total, total_pages = self.repo.list_review_queue(
            page=page,
            page_size=page_size,
            status=status,
            severity=severity,
            category=category,
            detection_method=detection_method,
            created_from=created_from,
            created_to=created_to,
            assigned_reviewer_id=assigned_filter,
            unassigned_only=unassigned_only,
            restrict_to_reviewer_id=restrict_reviewer,
            sort_by=sort_by,
            sort_order=sort_order,
        )

        items = [
            ReviewQueueItemRead(
                finding_id=finding.id,
                conversation_id=finding.conversation_id,
                external_conversation_id=ext_id,
                policy_id=finding.policy_id,
                policy_code=finding.policy.code if finding.policy else None,
                policy_name=finding.policy_version.name if finding.policy_version else None,
                policy_category=finding.policy_version.category if finding.policy_version else None,
                policy_version_id=finding.policy_version_id,
                policy_version_number=finding.policy_version.version_number if finding.policy_version else None,
                rule_id=finding.rule_id,
                severity=finding.severity,
                status=finding.status,
                detection_method=finding.detection_method,
                confidence=finding.confidence,
                assigned_reviewer_id=finding.assigned_reviewer_id,
                assigned_reviewer_name=(
                    finding.assigned_reviewer.full_name if finding.assigned_reviewer else None
                ),
                assigned_at=finding.assigned_at,
                review_started_at=finding.review_started_at,
                review_completed_at=finding.review_completed_at,
                version_lock=finding.version_lock,
                created_at=finding.created_at,
            )
            for finding, ext_id in rows
        ]
        return ReviewQueueResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_review_context(self, finding_id: UUID, *, current_user: User) -> ReviewContextRead:
        finding = self.repo.get_finding_for_review(finding_id)
        if finding is None:
            raise ResourceNotFoundError(f"Finding '{finding_id}' was not found.", code="FINDING_NOT_FOUND")
        self._ensure_reviewer_can_access_finding(finding, current_user)
        self._validate_evidence_and_policy_before_verify(finding)

        conversation = self.repo.get_conversation_with_turns(finding.conversation_id)
        assert conversation is not None

        evidence_turn_ids = {ev.conversation_turn_id for ev in finding.evidence_references}
        ordered_turns = sorted(conversation.turns, key=lambda t: t.turn_number)

        return ReviewContextRead(
            finding_id=finding.id,
            conversation_id=conversation.id,
            external_conversation_id=conversation.external_conversation_id,
            status=finding.status,
            severity=finding.severity,
            rule_id=finding.rule_id,
            detection_method=finding.detection_method,
            automated_explanation=finding.reason,
            confidence=finding.confidence,
            uncertainty_reason=finding.uncertainty_reason,
            recommended_review_action=finding.recommended_review_action,
            prompt_version=finding.prompt_version,
            model_name=finding.model_name,
            assigned_reviewer_id=finding.assigned_reviewer_id,
            assigned_reviewer_name=(
                finding.assigned_reviewer.full_name if finding.assigned_reviewer else None
            ),
            assigned_at=finding.assigned_at,
            review_started_at=finding.review_started_at,
            review_completed_at=finding.review_completed_at,
            version_lock=finding.version_lock,
            created_at=finding.created_at,
            policy=ReviewPolicyContextRead(
                policy_id=finding.policy_id,
                policy_code=finding.policy.code,
                policy_name=finding.policy_version.name,
                category=finding.policy_version.category,
                policy_version_id=finding.policy_version_id,
                version_number=finding.policy_version.version_number,
                severity=finding.policy_version.severity,
                description=finding.policy_version.description,
                rule_id=finding.policy_version.rule_id,
                rule_configuration=dict(finding.policy_version.rule_configuration or {}),
            ),
            evidence_references=[
                EvidenceReferenceRead.model_validate(ev) for ev in finding.evidence_references
            ],
            conversation_turns=[
                ReviewTurnContextRead(
                    id=turn.id,
                    turn_number=turn.turn_number,
                    speaker=turn.speaker,
                    text=turn.text,
                    timestamp=turn.timestamp,
                    is_evidence=turn.id in evidence_turn_ids,
                )
                for turn in ordered_turns
            ],
            review_actions=[
                ReviewActionRead.from_orm_action(act)
                for act in sorted(finding.review_actions, key=lambda a: a.created_at)
            ],
        )

    def assign_finding(
        self,
        finding_id: UUID,
        payload: ReviewAssignRequest,
        *,
        current_user: User,
        request_id: str | None = None,
    ) -> ReviewDecisionResponse:
        if current_user.role.name != RoleName.ADMIN.value:
            self._record_rejected_security_event(
                finding_id=finding_id,
                actor=current_user,
                action=ReviewActionType.ASSIGN.value,
                reason="Only Admin users can assign findings.",
                request_id=request_id,
            )
            raise AuthorizationError("Only Admins can assign or reassign findings.", code="INSUFFICIENT_ROLE")

        target_user = self.users.get_by_id(payload.reviewer_id)
        if target_user is None or not target_user.is_active:
            raise DomainValidationError(
                "Target reviewer does not exist or is inactive.",
                code="INVALID_REVIEWER",
            )
        if target_user.role.name not in (RoleName.REVIEWER.value, RoleName.ADMIN.value):
            raise DomainValidationError(
                "Target user must hold Reviewer or Admin role.",
                code="INVALID_REVIEWER_ROLE",
            )

        with audit_chain_write_guard(self.db):
            finding = self.repo.get_finding_for_review(finding_id, lock_for_update=True)
            if finding is None:
                raise ResourceNotFoundError(f"Finding '{finding_id}' was not found.", code="FINDING_NOT_FOUND")

            if finding.status in TERMINAL_DECISION_STATUSES:
                raise ConflictError(
                    f"Cannot assign finding in status '{finding.status}'. Reopen it first.",
                    code="INVALID_STATUS_TRANSITION",
                )

            prev_snapshot = _finding_state_snapshot(finding)
            prev_status = finding.status
            current_lock = finding.version_lock
            next_lock = current_lock + 1
            new_status = (
                FindingStatus.REVIEW_REQUIRED.value
                if prev_status in (FindingStatus.DETECTED.value, FindingStatus.SUSPECTED.value)
                else prev_status
            )
            is_reassignment = (
                finding.assigned_reviewer_id is not None
                and finding.assigned_reviewer_id != target_user.id
            )
            action_type = (
                ReviewActionType.REASSIGN.value if is_reassignment else ReviewActionType.ASSIGN.value
            )
            audit_type = (
                AuditEventType.REVIEWER_REASSIGNED.value
                if is_reassignment
                else AuditEventType.REVIEWER_ASSIGNED.value
            )
            now = datetime.now(timezone.utc)

            ok = self.repo.optimistic_update_finding(
                finding_id=finding.id,
                expected_version_lock=current_lock,
                values={
                    "assigned_reviewer_id": target_user.id,
                    "assigned_at": now,
                    "status": new_status,
                    "updated_at": now,
                },
            )
            if not ok:
                self.db.rollback()
                raise ConflictError(
                    "Concurrent modification detected while assigning finding.",
                    code="CONCURRENT_REVIEW_CONFLICT",
                )

            review_action = ReviewAction(
                finding_id=finding.id,
                reviewer_id=current_user.id,
                action=action_type,
                previous_status=prev_status,
                new_status=new_status,
                comment=payload.comment or f"Assigned to reviewer {target_user.email}",
                created_at=now,
            )
            self.repo.add_review_action(review_action)

            new_snapshot = {
                "status": new_status,
                "assigned_reviewer_id": str(target_user.id),
                "version_lock": next_lock,
            }
            audit_event = self.audit.record_event_in_tx(
                entity_type="finding",
                entity_id=finding.id,
                event_type=audit_type,
                actor_id=current_user.id,
                actor_role=current_user.role.name,
                previous_state=prev_snapshot,
                new_state=new_snapshot,
                action_details={
                    "action": action_type,
                    "assigned_to_user_id": str(target_user.id),
                    "comment": payload.comment,
                },
                request_id=request_id,
            )
            self.db.commit()

            return ReviewDecisionResponse(
                finding_id=finding.id,
                previous_status=prev_status,
                new_status=new_status,
                reviewer_id=current_user.id,
                assigned_reviewer_id=target_user.id,
                action=action_type,
                version_lock=new_snapshot["version_lock"],
                review_action_id=review_action.id,
                audit_event_id=audit_event.id,
                created_at=now,
            )

    def release_finding(
        self,
        finding_id: UUID,
        payload: ReviewReleaseRequest,
        *,
        current_user: User,
        request_id: str | None = None,
    ) -> ReviewDecisionResponse:
        if current_user.role.name not in (RoleName.ADMIN.value, RoleName.REVIEWER.value):
            raise AuthorizationError("Only Admins or assigned Reviewers can release findings.", code="INSUFFICIENT_ROLE")

        with audit_chain_write_guard(self.db):
            finding = self.repo.get_finding_for_review(finding_id, lock_for_update=True)
            if finding is None:
                raise ResourceNotFoundError(f"Finding '{finding_id}' was not found.", code="FINDING_NOT_FOUND")

            if (
                current_user.role.name == RoleName.REVIEWER.value
                and finding.assigned_reviewer_id != current_user.id
            ):
                self._record_rejected_security_event(
                    finding_id=finding.id,
                    actor=current_user,
                    action=ReviewActionType.RELEASE.value,
                    reason="Reviewer attempted to release another reviewer's assignment.",
                    request_id=request_id,
                )
                raise AuthorizationError(
                    "Reviewers can only release findings assigned to themselves.",
                    code="REVIEW_ASSIGNED_TO_OTHER",
                )

            if finding.status in TERMINAL_DECISION_STATUSES:
                raise ConflictError(
                    f"Cannot release finding in terminal status '{finding.status}'.",
                    code="INVALID_STATUS_TRANSITION",
                )

            prev_snapshot = _finding_state_snapshot(finding)
            prev_status = finding.status
            current_lock = finding.version_lock
            next_lock = current_lock + 1
            new_status = (
                FindingStatus.REVIEW_REQUIRED.value
                if prev_status == FindingStatus.UNDER_REVIEW.value
                else prev_status
            )
            now = datetime.now(timezone.utc)

            ok = self.repo.optimistic_update_finding(
                finding_id=finding.id,
                expected_version_lock=current_lock,
                values={
                    "assigned_reviewer_id": None,
                    "assigned_at": None,
                    "review_started_at": None,
                    "status": new_status,
                    "updated_at": now,
                },
            )
            if not ok:
                self.db.rollback()
                raise ConflictError("Concurrent modification detected.", code="CONCURRENT_REVIEW_CONFLICT")

            review_action = ReviewAction(
                finding_id=finding.id,
                reviewer_id=current_user.id,
                action=ReviewActionType.RELEASE.value,
                previous_status=prev_status,
                new_status=new_status,
                comment=payload.comment or "Released back to unassigned review queue.",
                created_at=now,
            )
            self.repo.add_review_action(review_action)

            new_snapshot = {
                "status": new_status,
                "assigned_reviewer_id": None,
                "version_lock": next_lock,
            }
            audit_event = self.audit.record_event_in_tx(
                entity_type="finding",
                entity_id=finding.id,
                event_type=AuditEventType.REVIEWER_RELEASED.value,
                actor_id=current_user.id,
                actor_role=current_user.role.name,
                previous_state=prev_snapshot,
                new_state=new_snapshot,
                action_details={"action": ReviewActionType.RELEASE.value, "comment": payload.comment},
                request_id=request_id,
            )
            self.db.commit()

            return ReviewDecisionResponse(
                finding_id=finding.id,
                previous_status=prev_status,
                new_status=new_status,
                reviewer_id=current_user.id,
                assigned_reviewer_id=None,
                action=ReviewActionType.RELEASE.value,
                version_lock=new_snapshot["version_lock"],
                review_action_id=review_action.id,
                audit_event_id=audit_event.id,
                created_at=now,
            )

    def start_review(
        self,
        finding_id: UUID,
        payload: ReviewStartRequest | None,
        *,
        current_user: User,
        request_id: str | None = None,
    ) -> ReviewDecisionResponse:
        if current_user.role.name not in (RoleName.ADMIN.value, RoleName.REVIEWER.value):
            self._record_rejected_security_event(
                finding_id=finding_id,
                actor=current_user,
                action=ReviewActionType.START_REVIEW.value,
                reason="Role not permitted to start human review.",
                request_id=request_id,
            )
            raise AuthorizationError("Only Reviewers or Admins can start reviews.", code="INSUFFICIENT_ROLE")

        with audit_chain_write_guard(self.db):
            finding = self.repo.get_finding_for_review(finding_id, lock_for_update=True)
            if finding is None:
                raise ResourceNotFoundError(f"Finding '{finding_id}' was not found.", code="FINDING_NOT_FOUND")

            if (
                finding.assigned_reviewer_id is not None
                and finding.assigned_reviewer_id != current_user.id
                and current_user.role.name != RoleName.ADMIN.value
            ):
                self._record_rejected_security_event(
                    finding_id=finding.id,
                    actor=current_user,
                    action=ReviewActionType.START_REVIEW.value,
                    reason="Finding assigned to another reviewer.",
                    request_id=request_id,
                )
                raise AuthorizationError(
                    "This finding is already assigned to another reviewer.",
                    code="REVIEW_ASSIGNED_TO_OTHER",
                )

            if payload and payload.expected_version_lock is not None and payload.expected_version_lock != finding.version_lock:
                raise ConflictError(
                    "Finding was modified concurrently; refresh review context before starting.",
                    code="CONCURRENT_REVIEW_CONFLICT",
                )

            validate_status_transition(finding.status, FindingStatus.UNDER_REVIEW.value)
            prev_snapshot = _finding_state_snapshot(finding)
            prev_status = finding.status
            current_lock = finding.version_lock
            next_lock = current_lock + 1
            new_assignee = finding.assigned_reviewer_id or current_user.id
            now = datetime.now(timezone.utc)

            ok = self.repo.optimistic_update_finding(
                finding_id=finding.id,
                expected_version_lock=current_lock,
                values={
                    "status": FindingStatus.UNDER_REVIEW.value,
                    "assigned_reviewer_id": new_assignee,
                    "assigned_at": finding.assigned_at or now,
                    "review_started_at": now,
                    "updated_at": now,
                },
            )
            if not ok:
                self.db.rollback()
                raise ConflictError("Concurrent modification detected.", code="CONCURRENT_REVIEW_CONFLICT")

            review_action = ReviewAction(
                finding_id=finding.id,
                reviewer_id=current_user.id,
                action=ReviewActionType.START_REVIEW.value,
                previous_status=prev_status,
                new_status=FindingStatus.UNDER_REVIEW.value,
                comment="Review started.",
                created_at=now,
            )
            self.repo.add_review_action(review_action)

            new_snapshot = {
                "status": FindingStatus.UNDER_REVIEW.value,
                "assigned_reviewer_id": str(new_assignee),
                "version_lock": next_lock,
            }
            audit_event = self.audit.record_event_in_tx(
                entity_type="finding",
                entity_id=finding.id,
                event_type=AuditEventType.REVIEW_STARTED.value,
                actor_id=current_user.id,
                actor_role=current_user.role.name,
                previous_state=prev_snapshot,
                new_state=new_snapshot,
                action_details={"action": ReviewActionType.START_REVIEW.value},
                request_id=request_id,
            )
            self.db.commit()

            return ReviewDecisionResponse(
                finding_id=finding.id,
                previous_status=prev_status,
                new_status=FindingStatus.UNDER_REVIEW.value,
                reviewer_id=current_user.id,
                assigned_reviewer_id=new_assignee,
                action=ReviewActionType.START_REVIEW.value,
                version_lock=new_snapshot["version_lock"],
                review_action_id=review_action.id,
                audit_event_id=audit_event.id,
                created_at=now,
            )

    def submit_decision(
        self,
        finding_id: UUID,
        payload: ReviewDecisionRequest,
        *,
        current_user: User,
        request_id: str | None = None,
    ) -> ReviewDecisionResponse:
        if current_user.role.name not in (RoleName.ADMIN.value, RoleName.REVIEWER.value):
            self._record_rejected_security_event(
                finding_id=finding_id,
                actor=current_user,
                action=payload.action.value,
                reason="Role not permitted to submit review decisions.",
                request_id=request_id,
            )
            raise AuthorizationError(
                "Only Reviewers or Admins can submit verification decisions.",
                code="INSUFFICIENT_ROLE",
            )

        action_to_status = {
            ReviewDecisionType.VERIFY: (FindingStatus.VERIFIED.value, AuditEventType.FINDING_VERIFIED.value),
            ReviewDecisionType.MARK_FALSE_POSITIVE: (
                FindingStatus.FALSE_POSITIVE.value,
                AuditEventType.FINDING_MARKED_FALSE_POSITIVE.value,
            ),
            ReviewDecisionType.DISMISS: (FindingStatus.DISMISSED.value, AuditEventType.FINDING_DISMISSED.value),
        }
        target_status, audit_type = action_to_status[payload.action]

        with audit_chain_write_guard(self.db):
            finding = self.repo.get_finding_for_review(finding_id, lock_for_update=True)
            if finding is None:
                raise ResourceNotFoundError(f"Finding '{finding_id}' was not found.", code="FINDING_NOT_FOUND")

            if (
                current_user.role.name == RoleName.REVIEWER.value
                and finding.assigned_reviewer_id != current_user.id
            ):
                self._record_rejected_security_event(
                    finding_id=finding.id,
                    actor=current_user,
                    action=payload.action.value,
                    reason="Reviewer must be assigned to the finding before submitting a decision.",
                    request_id=request_id,
                )
                raise AuthorizationError(
                    "You must start and own this review before submitting a decision.",
                    code="REVIEW_OWNERSHIP_REQUIRED",
                )

            if payload.expected_version_lock is not None and payload.expected_version_lock != finding.version_lock:
                raise ConflictError(
                    "Concurrent decision conflict: finding version_lock has changed.",
                    code="CONCURRENT_REVIEW_CONFLICT",
                )

            validate_status_transition(finding.status, target_status)

            if payload.action == ReviewDecisionType.VERIFY:
                self._validate_evidence_and_policy_before_verify(finding)

            prev_snapshot = _finding_state_snapshot(finding)
            prev_status = finding.status
            current_lock = finding.version_lock
            next_lock = current_lock + 1
            now = datetime.now(timezone.utc)

            ok = self.repo.optimistic_update_finding(
                finding_id=finding.id,
                expected_version_lock=current_lock,
                values={
                    "status": target_status,
                    "review_completed_at": now,
                    "updated_at": now,
                },
            )
            if not ok:
                self.db.rollback()
                raise ConflictError(
                    "Concurrent decision conflict detected.",
                    code="CONCURRENT_REVIEW_CONFLICT",
                )

            review_action = ReviewAction(
                finding_id=finding.id,
                reviewer_id=current_user.id,
                action=payload.action.value,
                previous_status=prev_status,
                new_status=target_status,
                comment=payload.comment,
                created_at=now,
            )
            self.repo.add_review_action(review_action)

            new_snapshot = {
                "status": target_status,
                "assigned_reviewer_id": str(finding.assigned_reviewer_id) if finding.assigned_reviewer_id else None,
                "version_lock": next_lock,
            }
            audit_event = self.audit.record_event_in_tx(
                entity_type="finding",
                entity_id=finding.id,
                event_type=audit_type,
                actor_id=current_user.id,
                actor_role=current_user.role.name,
                previous_state=prev_snapshot,
                new_state=new_snapshot,
                action_details={
                    "action": payload.action.value,
                    "comment": payload.comment,
                    "policy_version_id": str(finding.policy_version_id),
                },
                request_id=request_id,
            )
            self.db.commit()

            logger.info(
                "Submitted review decision %s on finding %s",
                payload.action.value,
                finding.id,
                extra={"user_id": str(current_user.id), "request_id": request_id},
            )
            return ReviewDecisionResponse(
                finding_id=finding.id,
                previous_status=prev_status,
                new_status=target_status,
                reviewer_id=current_user.id,
                assigned_reviewer_id=finding.assigned_reviewer_id,
                action=payload.action.value,
                version_lock=new_snapshot["version_lock"],
                review_action_id=review_action.id,
                audit_event_id=audit_event.id,
                created_at=now,
            )

    def reopen_finding(
        self,
        finding_id: UUID,
        payload: ReviewReopenRequest,
        *,
        current_user: User,
        request_id: str | None = None,
    ) -> ReviewDecisionResponse:
        if current_user.role.name not in (RoleName.ADMIN.value, RoleName.REVIEWER.value):
            self._record_rejected_security_event(
                finding_id=finding_id,
                actor=current_user,
                action=ReviewActionType.REOPEN.value,
                reason="Role not permitted to reopen finding.",
                request_id=request_id,
            )
            raise AuthorizationError("Only Admins or Reviewers can reopen findings.", code="INSUFFICIENT_ROLE")

        with audit_chain_write_guard(self.db):
            finding = self.repo.get_finding_for_review(finding_id, lock_for_update=True)
            if finding is None:
                raise ResourceNotFoundError(f"Finding '{finding_id}' was not found.", code="FINDING_NOT_FOUND")

            if (
                current_user.role.name == RoleName.REVIEWER.value
                and finding.assigned_reviewer_id != current_user.id
            ):
                self._record_rejected_security_event(
                    finding_id=finding.id,
                    actor=current_user,
                    action=ReviewActionType.REOPEN.value,
                    reason="Reviewer cannot reopen a finding assigned to someone else.",
                    request_id=request_id,
                )
                raise AuthorizationError(
                    "Reviewers can only reopen findings assigned to them.",
                    code="REVIEW_ASSIGNED_TO_OTHER",
                )

            if payload.expected_version_lock is not None and payload.expected_version_lock != finding.version_lock:
                raise ConflictError(
                    "Concurrent modification detected while reopening finding.",
                    code="CONCURRENT_REVIEW_CONFLICT",
                )

            validate_status_transition(finding.status, FindingStatus.REVIEW_REQUIRED.value)
            prev_snapshot = _finding_state_snapshot(finding)
            prev_status = finding.status
            current_lock = finding.version_lock
            next_lock = current_lock + 1
            now = datetime.now(timezone.utc)

            ok = self.repo.optimistic_update_finding(
                finding_id=finding.id,
                expected_version_lock=current_lock,
                values={
                    "status": FindingStatus.REVIEW_REQUIRED.value,
                    "review_completed_at": None,
                    "updated_at": now,
                },
            )
            if not ok:
                self.db.rollback()
                raise ConflictError("Concurrent modification detected.", code="CONCURRENT_REVIEW_CONFLICT")

            review_action = ReviewAction(
                finding_id=finding.id,
                reviewer_id=current_user.id,
                action=ReviewActionType.REOPEN.value,
                previous_status=prev_status,
                new_status=FindingStatus.REVIEW_REQUIRED.value,
                comment=payload.reason,
                created_at=now,
            )
            self.repo.add_review_action(review_action)

            new_snapshot = {
                "status": FindingStatus.REVIEW_REQUIRED.value,
                "assigned_reviewer_id": str(finding.assigned_reviewer_id) if finding.assigned_reviewer_id else None,
                "version_lock": next_lock,
            }
            audit_event = self.audit.record_event_in_tx(
                entity_type="finding",
                entity_id=finding.id,
                event_type=AuditEventType.FINDING_REOPENED.value,
                actor_id=current_user.id,
                actor_role=current_user.role.name,
                previous_state=prev_snapshot,
                new_state=new_snapshot,
                action_details={
                    "action": ReviewActionType.REOPEN.value,
                    "reason": payload.reason,
                    "previous_decision_status": prev_status,
                },
                request_id=request_id,
            )
            self.db.commit()

            return ReviewDecisionResponse(
                finding_id=finding.id,
                previous_status=prev_status,
                new_status=FindingStatus.REVIEW_REQUIRED.value,
                reviewer_id=current_user.id,
                assigned_reviewer_id=finding.assigned_reviewer_id,
                action=ReviewActionType.REOPEN.value,
                version_lock=new_snapshot["version_lock"],
                review_action_id=review_action.id,
                audit_event_id=audit_event.id,
                created_at=now,
            )
