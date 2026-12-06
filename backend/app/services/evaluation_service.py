"""Deterministic conversation evaluation, idempotency, and finding persistence service."""

import hashlib
import logging
import time
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.models.analysis_run import AnalysisRun, AnalysisRunStatus
from app.models.audit_event import AuditEventType
from app.models.conversation import Conversation, ConversationStatus
from app.models.finding import EvidenceReference, Finding
from app.repositories.analysis_run_repository import AnalysisRunRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.policy_repository import PolicyRepository
from app.rules.context import build_conversation_context
from app.rules.engine import (
    ENGINE_VERSION,
    DeterministicRuleEngine,
    build_active_policy_specs,
    compute_run_fingerprint,
)
from app.schemas.evaluation import EvaluationSummaryResponse
from app.schemas.finding import FindingRead
from app.services.audit_service import AuditService, audit_chain_write_guard

logger = logging.getLogger("voxguard.evaluation")


def _compute_finding_dedup_key(
    *,
    policy_version_id: UUID,
    rule_id: str,
    evidence_turn_ids: list[UUID],
) -> str:
    turns_part = ",".join(sorted(str(tid) for tid in evidence_turn_ids))
    raw = f"{policy_version_id}:{rule_id}:{turns_part}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _to_evaluation_response(
    *,
    run: AnalysisRun,
    external_conversation_id: str,
    idempotent_replay: bool,
) -> EvaluationSummaryResponse:
    ordered_findings = sorted(
        run.findings,
        key=lambda f: (str(f.policy_id), f.rule_id, str(f.id)),
    )
    return EvaluationSummaryResponse(
        analysis_run_id=run.id,
        conversation_id=run.conversation_id,
        external_conversation_id=external_conversation_id,
        status=run.status,
        engine_version=run.engine_version,
        run_fingerprint=run.run_fingerprint,
        idempotent_replay=idempotent_replay,
        rules_evaluated_count=run.rules_evaluated_count,
        findings_count=run.findings_count,
        deterministic_latency_ms=run.deterministic_latency_ms,
        policy_snapshot=list(run.policy_snapshot_json or []),
        started_at=run.started_at,
        completed_at=run.completed_at,
        findings=[FindingRead.from_orm_finding(f) for f in ordered_findings],
    )


class EvaluationService:
    """Orchestrates deterministic evaluation and atomic finding persistence."""

    def __init__(self, db: Session, engine: DeterministicRuleEngine | None = None) -> None:
        self.db = db
        self.conversations = ConversationRepository(db)
        self.policies = PolicyRepository(db)
        self.runs = AnalysisRunRepository(db)
        self.engine = engine or DeterministicRuleEngine()

    def evaluate_conversation(
        self,
        conversation_id: UUID,
        *,
        policy_ids: list[UUID] | None = None,
        actor_user_id: UUID | None = None,
    ) -> EvaluationSummaryResponse:
        conversation = self.conversations.get_by_id(conversation_id)
        if conversation is None:
            raise ResourceNotFoundError(
                f"Conversation '{conversation_id}' was not found.",
                code="CONVERSATION_NOT_FOUND",
            )

        active_policies = self.policies.list_active_policies(policy_ids=policy_ids)
        policy_specs = build_active_policy_specs(active_policies)
        run_fingerprint = compute_run_fingerprint(
            conversation_id=conversation.id,
            conversation_fingerprint=conversation.fingerprint,
            policy_specs=policy_specs,
            engine_version=ENGINE_VERSION,
        )

        # Fast-path idempotency check before executing rules.
        existing_run = self.runs.get_completed_run(conversation.id, run_fingerprint)
        if existing_run is not None:
            return _to_evaluation_response(
                run=existing_run,
                external_conversation_id=conversation.external_conversation_id,
                idempotent_replay=True,
            )

        context = build_conversation_context(conversation)
        started_at = datetime.now(timezone.utc)
        eval_output = self.engine.evaluate(context, policy_specs)

        # Acquire row lock on PostgreSQL and persist atomically.
        dialect_name = self.db.bind.dialect.name if self.db.bind is not None else ""
        max_attempts = 4 if dialect_name == "sqlite" else 2

        for attempt in range(max_attempts):
            try:
                with audit_chain_write_guard(self.db):
                    if dialect_name == "postgresql":
                        self.db.scalar(
                            select(Conversation.id)
                            .where(Conversation.id == conversation.id)
                            .with_for_update()
                        )

                    # Double-check after acquiring lock in case a concurrent request just finished.
                    winner = self.runs.get_completed_run(conversation.id, run_fingerprint)
                    if winner is not None:
                        self.db.rollback()
                        return _to_evaluation_response(
                            run=winner,
                            external_conversation_id=conversation.external_conversation_id,
                            idempotent_replay=True,
                        )

                    run = AnalysisRun(
                        conversation_id=conversation.id,
                        run_fingerprint=eval_output.run_fingerprint,
                        status=AnalysisRunStatus.COMPLETED.value,
                        engine_version=eval_output.engine_version,
                        policy_snapshot_json=eval_output.policy_snapshot,
                        rules_evaluated_count=eval_output.rules_evaluated_count,
                        findings_count=len(eval_output.triggered_results),
                        deterministic_latency_ms=eval_output.deterministic_latency_ms,
                        triggered_by=actor_user_id,
                        started_at=started_at,
                        completed_at=datetime.now(timezone.utc),
                    )
                    self.db.add(run)
                    self.db.flush()

                    audit_svc = AuditService(self.db)
                    for result in eval_output.triggered_results:
                        dedup_key = _compute_finding_dedup_key(
                            policy_version_id=result.policy_version_id,
                            rule_id=result.rule_id,
                            evidence_turn_ids=result.evidence_turn_ids,
                        )
                        finding = Finding(
                            conversation_id=conversation.id,
                            analysis_run_id=run.id,
                            policy_id=result.policy_id,
                            policy_version_id=result.policy_version_id,
                            rule_id=result.rule_id,
                            severity=result.severity,
                            status=result.status,
                            reason=result.reason,
                            detection_method=result.detection_method,
                            confidence=result.confidence,
                            dedup_key=dedup_key,
                        )
                        for ev in result.evidence:
                            finding.evidence_references.append(
                                EvidenceReference(
                                    conversation_id=conversation.id,
                                    conversation_turn_id=ev.conversation_turn_id,
                                    turn_number=ev.turn_number,
                                    evidence_text=ev.evidence_text,
                                    evidence_type=ev.evidence_type,
                                )
                            )
                        self.db.add(finding)
                        self.db.flush()
                        audit_svc.record_event_in_tx(
                            entity_type="finding",
                            entity_id=finding.id,
                            event_type=AuditEventType.FINDING_CREATED.value,
                            actor_id=actor_user_id,
                            actor_role="system",
                            previous_state=None,
                            new_state={
                                "status": finding.status,
                                "severity": finding.severity,
                                "detection_method": finding.detection_method,
                                "policy_version_id": str(finding.policy_version_id),
                            },
                            action_details={
                                "analysis_run_id": str(run.id),
                                "rule_id": finding.rule_id,
                            },
                        )

                    conversation.status = ConversationStatus.EVALUATED_DETERMINISTIC.value
                    self.db.commit()

                persisted = self.runs.get_by_id_with_findings(run.id)
                assert persisted is not None
                logger.info(
                    "Completed deterministic evaluation",
                    extra={
                        "conversation_id": str(conversation.id),
                        "user_id": str(actor_user_id),
                    },
                )
                return _to_evaluation_response(
                    run=persisted,
                    external_conversation_id=conversation.external_conversation_id,
                    idempotent_replay=False,
                )

            except IntegrityError:
                self.db.rollback()
                winner = self.runs.get_completed_run(conversation.id, run_fingerprint)
                if winner is not None:
                    return _to_evaluation_response(
                        run=winner,
                        external_conversation_id=conversation.external_conversation_id,
                        idempotent_replay=True,
                    )
                if attempt == max_attempts - 1:
                    raise
                time.sleep(0.02 * (attempt + 1))

            except OperationalError:
                self.db.rollback()
                if attempt == max_attempts - 1:
                    raise
                time.sleep(0.03 * (attempt + 1))

            except Exception:
                self.db.rollback()
                raise

        raise RuntimeError("Unreachable evaluation retry state.")
