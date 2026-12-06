"""LangGraph node implementations for the hybrid deterministic + AI analysis workflow."""

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from uuid import UUID

from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.ai.chains.semantic_chain import SemanticAnalysisChain
from app.ai.config import AIConfig
from app.ai.graph.state import AnalysisWorkflowState
from app.ai.llm_provider import (
    LLMInvalidOutputError,
    LLMProviderError,
    LLMProviderUnavailableError,
    LLMTimeoutError,
)
from app.ai.prompts.relevance_check import evaluate_ai_necessity
from app.ai.prompts.semantic_analysis import PROMPT_VERSION
from app.ai.services.result_validator import validate_and_reconcile_ai_output
from app.core.exceptions import ConflictError, DomainValidationError, ResourceNotFoundError
from app.models.analysis_run import AIExecutionStatus, AnalysisMethod, AnalysisRun, AnalysisRunStatus
from app.models.audit_event import AuditEventType
from app.models.conversation import Conversation, ConversationStatus
from app.models.finding import DetectionMethod, EvidenceReference, Finding, FindingStatus
from app.repositories.analysis_run_repository import AnalysisRunRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.policy_repository import PolicyRepository
from app.rules.context import build_conversation_context
from app.rules.engine import ENGINE_VERSION, ActivePolicySpec, DeterministicRuleEngine, build_active_policy_specs
from app.services.audit_service import AuditService, audit_chain_write_guard

logger = logging.getLogger("voxguard.ai.workflow")


def compute_hybrid_run_fingerprint(
    *,
    conversation_id: UUID,
    conversation_fingerprint: str,
    policy_specs: list[ActivePolicySpec],
    enable_ai: bool,
    prompt_version: str,
    model_name: str,
) -> str:
    """Compute a stable SHA-256 fingerprint for a LangGraph analysis run."""
    canonical = {
        "analysis_method": AnalysisMethod.HYBRID.value if enable_ai else AnalysisMethod.DETERMINISTIC.value,
        "conversation_id": str(conversation_id),
        "conversation_fingerprint": conversation_fingerprint,
        "engine_version": ENGINE_VERSION,
        "enable_ai": enable_ai,
        "prompt_version": prompt_version if enable_ai else None,
        "model_name": model_name if enable_ai else None,
        "policies": [
            {
                "policy_id": str(spec.policy_id),
                "policy_version_id": str(spec.policy_version_id),
                "config_checksum": spec.config_checksum,
            }
            for spec in sorted(policy_specs, key=lambda item: str(item.policy_id))
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _compute_dedup_key(
    *,
    policy_version_id: UUID,
    rule_id: str,
    detection_method: str,
    evidence_turn_ids: list[UUID],
) -> str:
    turns_part = ",".join(sorted(str(tid) for tid in evidence_turn_ids))
    raw = f"{policy_version_id}:{rule_id}:{detection_method}:{turns_part}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class WorkflowNodes:
    """Stateful dependency wrapper providing clean LangGraph node callables."""

    def __init__(
        self,
        *,
        db: Session,
        ai_config: AIConfig,
        chat_model: BaseChatModel | None = None,
        deterministic_engine: DeterministicRuleEngine | None = None,
    ) -> None:
        self.db = db
        self.ai_config = ai_config
        self.chat_model = chat_model
        self.conversations = ConversationRepository(db)
        self.policies = PolicyRepository(db)
        self.runs = AnalysisRunRepository(db)
        self.deterministic_engine = deterministic_engine or DeterministicRuleEngine()

    def input_validation(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        conversation = self.conversations.get_by_id(state["conversation_id"])
        if conversation is None:
            raise ResourceNotFoundError(
                f"Conversation '{state['conversation_id']}' was not found.",
                code="CONVERSATION_NOT_FOUND",
            )
        if not conversation.turns:
            raise DomainValidationError(
                "Conversation has no turns to analyze.",
                code="EMPTY_CONVERSATION",
            )
        return {"conversation": conversation}

    def preprocess_conversation(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        context = build_conversation_context(state["conversation"])
        return {"context": context}

    def load_policies(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        conversation = state["conversation"]
        active_policies = self.policies.list_active_policies(policy_ids=state.get("policy_ids"))
        policy_specs = build_active_policy_specs(active_policies)
        enable_ai = state.get("enable_ai", True)
        configured_model = (
            getattr(self.chat_model, "model_name", None)
            or getattr(self.chat_model, "model", None)
            or self.ai_config.model_name
        )

        run_fingerprint = compute_hybrid_run_fingerprint(
            conversation_id=conversation.id,
            conversation_fingerprint=conversation.fingerprint,
            policy_specs=policy_specs,
            enable_ai=enable_ai,
            prompt_version=self.ai_config.prompt_version or PROMPT_VERSION,
            model_name=str(configured_model),
        )

        idempotency_key = state.get("idempotency_key")
        if idempotency_key:
            existing_by_key = self.runs.get_by_idempotency_key(idempotency_key)
            if existing_by_key is not None:
                if (
                    existing_by_key.conversation_id == conversation.id
                    and existing_by_key.run_fingerprint == run_fingerprint
                    and existing_by_key.status == AnalysisRunStatus.COMPLETED.value
                ):
                    return {
                        "policy_specs": policy_specs,
                        "run_fingerprint": run_fingerprint,
                        "idempotent_replay": True,
                        "persisted_run_id": existing_by_key.id,
                        "should_run_ai": False,
                    }
                raise ConflictError(
                    "Idempotency-Key was already used for a different analysis request.",
                    code="IDEMPOTENCY_KEY_CONFLICT",
                )

        existing_run = self.runs.get_completed_run(conversation.id, run_fingerprint)
        if existing_run is not None:
            return {
                "policy_specs": policy_specs,
                "run_fingerprint": run_fingerprint,
                "idempotent_replay": True,
                "persisted_run_id": existing_run.id,
                "should_run_ai": False,
            }

        return {
            "policy_specs": policy_specs,
            "run_fingerprint": run_fingerprint,
            "idempotent_replay": False,
        }

    def deterministic_evaluation(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        if state.get("idempotent_replay"):
            return {}
        output = self.deterministic_engine.evaluate(state["context"], state["policy_specs"])
        return {"deterministic_output": output}

    def ai_decision(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        if state.get("idempotent_replay"):
            return {"should_run_ai": False, "ai_decision_reason": "Idempotent replay."}

        enable_ai = state.get("enable_ai", True)
        provider_name = "custom_injected" if self.chat_model is not None else self.ai_config.provider
        decision = evaluate_ai_necessity(
            enable_ai=enable_ai,
            context=state["context"],
            policy_specs=state["policy_specs"],
            deterministic_results=state["deterministic_output"].results,
            provider_name=provider_name,
        )
        updates: AnalysisWorkflowState = {
            "should_run_ai": decision.should_run_ai,
            "ai_decision_reason": decision.reason,
        }
        if not decision.should_run_ai:
            updates["ai_status"] = (
                AIExecutionStatus.NOT_REQUESTED.value
                if not enable_ai
                else AIExecutionStatus.SKIPPED.value
            )
            updates["ai_latency_ms"] = 0
        return updates

    def semantic_analysis(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        chain = SemanticAnalysisChain(ai_config=self.ai_config, chat_model=self.chat_model)
        start = time.perf_counter()
        try:
            raw_output, model_name, prompt_version = chain.analyze(
                context=state["context"],
                policy_specs=state["policy_specs"],
                deterministic_results=state["deterministic_output"].results,
            )
            latency_ms = max(0, int(round((time.perf_counter() - start) * 1000)))
            return {
                "raw_llm_output": raw_output,
                "model_name": model_name,
                "prompt_version": prompt_version,
                "ai_latency_ms": latency_ms,
            }
        except LLMProviderUnavailableError as exc:
            latency_ms = max(0, int(round((time.perf_counter() - start) * 1000)))
            logger.info(
                "AI provider unavailable for conversation %s; falling back to deterministic results",
                state["conversation_id"],
            )
            return {
                "raw_llm_output": None,
                "ai_status": AIExecutionStatus.UNAVAILABLE.value,
                "ai_error_details": f"{exc.code}: {exc.message}",
                "ai_latency_ms": latency_ms,
                "model_name": self.ai_config.model_name,
                "prompt_version": PROMPT_VERSION,
            }
        except (LLMTimeoutError, LLMInvalidOutputError, LLMProviderError) as exc:
            latency_ms = max(0, int(round((time.perf_counter() - start) * 1000)))
            logger.warning(
                "AI semantic analysis failed (%s) for conversation %s; preserving deterministic results",
                exc.code,
                state["conversation_id"],
            )
            return {
                "raw_llm_output": None,
                "ai_status": AIExecutionStatus.FAILED.value,
                "ai_error_details": f"{exc.code}: {exc.message}",
                "ai_latency_ms": latency_ms,
                "model_name": self.ai_config.model_name,
                "prompt_version": PROMPT_VERSION,
            }

    def output_validation(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        raw_output = state.get("raw_llm_output")
        if raw_output is None:
            return {}
        report = validate_and_reconcile_ai_output(
            llm_output=raw_output,
            context=state["context"],
            policy_specs=state["policy_specs"],
            deterministic_results=state["deterministic_output"].results,
            min_confidence_threshold=self.ai_config.min_confidence_threshold,
        )
        return {"validation_report": report}

    def evidence_verification(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        report = state.get("validation_report")
        if report is None:
            return {"ai_status": AIExecutionStatus.FAILED.value}

        context = state["context"]
        for candidate in report.accepted_candidates:
            if not candidate.evidence:
                raise DomainValidationError("AI candidate passed without evidence.", code="MISSING_EVIDENCE")
            if candidate.status == FindingStatus.VERIFIED.value:
                raise DomainValidationError("AI cannot emit VERIFIED findings.", code="AI_CANNOT_VERIFY")
            for ev in candidate.evidence:
                if ev.conversation_turn_id not in context.turns_by_id:
                    raise DomainValidationError(
                        "Cross-conversation AI evidence blocked.",
                        code="CROSS_CONVERSATION_EVIDENCE",
                    )

        return {"ai_status": AIExecutionStatus.COMPLETED.value}

    def persist_results(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        if state.get("idempotent_replay"):
            return {}

        conversation = state["conversation"]
        det_output = state["deterministic_output"]
        report = state.get("validation_report")
        ai_candidates = report.accepted_candidates if report is not None else ()
        ai_status = state.get("ai_status", AIExecutionStatus.SKIPPED.value)
        enable_ai = state.get("enable_ai", True)
        run_fingerprint = state["run_fingerprint"]

        ai_summary_parts: list[str] = []
        raw_output = state.get("raw_llm_output")
        if raw_output is not None:
            ai_summary_parts.append(raw_output.analysis_summary)
        elif state.get("ai_decision_reason") and ai_status in (
            AIExecutionStatus.SKIPPED.value,
            AIExecutionStatus.NOT_REQUESTED.value,
        ):
            ai_summary_parts.append(state["ai_decision_reason"])
        if report is not None and report.notes:
            ai_summary_parts.extend(report.notes)
        ai_summary = " | ".join(ai_summary_parts) if ai_summary_parts else None

        dialect_name = self.db.bind.dialect.name if self.db.bind is not None else ""
        max_attempts = 4 if dialect_name == "sqlite" else 2
        started_at = datetime.now(timezone.utc)

        for attempt in range(max_attempts):
            try:
                with audit_chain_write_guard(self.db):
                    if dialect_name == "postgresql":
                        self.db.scalar(
                            select(Conversation.id)
                            .where(Conversation.id == conversation.id)
                            .with_for_update()
                        )

                    winner = self.runs.get_completed_run(conversation.id, run_fingerprint)
                    if winner is not None:
                        self.db.rollback()
                        return {"idempotent_replay": True, "persisted_run_id": winner.id}

                    total_findings = len(det_output.triggered_results) + len(ai_candidates)
                    run = AnalysisRun(
                        conversation_id=conversation.id,
                        run_fingerprint=run_fingerprint,
                        idempotency_key=state.get("idempotency_key"),
                        status=AnalysisRunStatus.COMPLETED.value,
                        analysis_method=(
                            AnalysisMethod.HYBRID.value if enable_ai else AnalysisMethod.DETERMINISTIC.value
                        ),
                        ai_status=ai_status,
                        engine_version=det_output.engine_version,
                        model_name=state.get("model_name"),
                        prompt_version=state.get("prompt_version"),
                        policy_snapshot_json=det_output.policy_snapshot,
                        rules_evaluated_count=det_output.rules_evaluated_count,
                        findings_count=total_findings,
                        deterministic_latency_ms=det_output.deterministic_latency_ms,
                        ai_latency_ms=state.get("ai_latency_ms", 0),
                        ai_summary=ai_summary,
                        ai_error_details=state.get("ai_error_details"),
                        triggered_by=state.get("actor_user_id"),
                        started_at=started_at,
                        completed_at=datetime.now(timezone.utc),
                    )
                    self.db.add(run)
                    self.db.flush()

                    audit_svc = AuditService(self.db)

                    # Persist Phase 3 deterministic findings unchanged
                    for result in det_output.triggered_results:
                        dedup_key = _compute_dedup_key(
                            policy_version_id=result.policy_version_id,
                            rule_id=result.rule_id,
                            detection_method=result.detection_method,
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
                            actor_id=state.get("actor_user_id"),
                            actor_role="system",
                            previous_state=None,
                            new_state={
                                "status": finding.status,
                                "severity": finding.severity,
                                "detection_method": finding.detection_method,
                                "policy_version_id": str(finding.policy_version_id),
                            },
                            action_details={"analysis_run_id": str(run.id), "rule_id": finding.rule_id},
                        )

                    # Persist Phase 4 AI candidate findings with AI_SEMANTIC provenance
                    for candidate in ai_candidates:
                        turn_ids = [ev.conversation_turn_id for ev in candidate.evidence]
                        dedup_key = _compute_dedup_key(
                            policy_version_id=candidate.policy_version_id,
                            rule_id=candidate.rule_id,
                            detection_method=candidate.detection_method,
                            evidence_turn_ids=turn_ids,
                        )
                        finding = Finding(
                            conversation_id=conversation.id,
                            analysis_run_id=run.id,
                            policy_id=candidate.policy_id,
                            policy_version_id=candidate.policy_version_id,
                            rule_id=candidate.rule_id,
                            severity=candidate.severity,
                            status=candidate.status,
                            reason=candidate.reason,
                            detection_method=DetectionMethod.AI_SEMANTIC.value,
                            confidence=candidate.confidence,
                            uncertainty_reason=candidate.uncertainty_reason,
                            recommended_review_action=candidate.recommended_review_action,
                            prompt_version=state.get("prompt_version"),
                            model_name=state.get("model_name"),
                            reconciled_with_deterministic=False,
                            dedup_key=dedup_key,
                        )
                        for ev in candidate.evidence:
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
                            actor_id=state.get("actor_user_id"),
                            actor_role="system",
                            previous_state=None,
                            new_state={
                                "status": finding.status,
                                "severity": finding.severity,
                                "detection_method": finding.detection_method,
                                "policy_version_id": str(finding.policy_version_id),
                            },
                            action_details={"analysis_run_id": str(run.id), "rule_id": finding.rule_id},
                        )

                    if ai_status == AIExecutionStatus.COMPLETED.value:
                        conversation.status = ConversationStatus.ANALYZED_HYBRID.value
                    elif ai_status in (AIExecutionStatus.FAILED.value, AIExecutionStatus.UNAVAILABLE.value):
                        conversation.status = ConversationStatus.ANALYZED_PARTIAL.value
                    else:
                        conversation.status = ConversationStatus.EVALUATED_DETERMINISTIC.value

                    self.db.commit()
                    return {"persisted_run_id": run.id}

            except IntegrityError:
                self.db.rollback()
                winner = self.runs.get_completed_run(conversation.id, run_fingerprint)
                if winner is not None:
                    return {"idempotent_replay": True, "persisted_run_id": winner.id}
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

        raise RuntimeError("Unreachable persistence retry state.")

    def finalize_results(self, state: AnalysisWorkflowState) -> AnalysisWorkflowState:
        run_id = state.get("persisted_run_id")
        if run_id is None:
            raise RuntimeError("Workflow finalized without persisted_run_id.")
        persisted = self.runs.get_by_id_with_findings(run_id)
        if persisted is None:
            raise ResourceNotFoundError(f"Analysis run '{run_id}' not found.")

        return {
            "final_response": {
                "run": persisted,
                "external_conversation_id": state["conversation"].external_conversation_id,
                "idempotent_replay": state.get("idempotent_replay", False),
                "ai_decision_reason": state.get("ai_decision_reason"),
            }
        }
