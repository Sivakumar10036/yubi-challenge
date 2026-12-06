"""Untrusted LLM output validation, evidence verification, and deterministic reconciliation."""

from dataclasses import dataclass
from uuid import UUID

from app.ai.schemas.semantic_result import (
    RecommendedReviewAction,
    SemanticAnalysisLLMOutput,
    SemanticCandidateFinding,
)
from app.models.finding import DetectionMethod, EvidenceType, FindingStatus
from app.rules.base import RuleEvidence, RuleResult
from app.rules.context import ConversationContext
from app.rules.engine import ActivePolicySpec
from app.rules.implementations.common import safe_excerpt


@dataclass(frozen=True)
class VerifiedAICandidate:
    """Validated, evidence-grounded AI finding ready for persistence."""

    policy_id: UUID
    policy_version_id: UUID
    rule_id: str
    severity: str
    status: str
    reason: str
    confidence: float
    uncertainty_reason: str | None
    recommended_review_action: str
    evidence: tuple[RuleEvidence, ...]
    detection_method: str = DetectionMethod.AI_SEMANTIC.value


@dataclass(frozen=True)
class ValidationAndReconciliationReport:
    """Outcome of validating and reconciling LLM candidate findings."""

    accepted_candidates: tuple[VerifiedAICandidate, ...]
    rejected_invalid_candidates: int
    reconciled_with_deterministic: int
    notes: tuple[str, ...]


def validate_and_reconcile_ai_output(
    *,
    llm_output: SemanticAnalysisLLMOutput,
    context: ConversationContext,
    policy_specs: list[ActivePolicySpec],
    deterministic_results: tuple[RuleResult, ...],
    min_confidence_threshold: float,
) -> ValidationAndReconciliationReport:
    """Validate untrusted LLM output and reconcile against Phase 3 deterministic findings."""
    specs_by_policy_id = {spec.policy_id: spec for spec in policy_specs}
    triggered_det_by_policy: dict[UUID, list[RuleResult]] = {}
    for det in deterministic_results:
        if det.triggered:
            triggered_det_by_policy.setdefault(det.policy_id, []).append(det)

    accepted: list[VerifiedAICandidate] = []
    rejected_count = 0
    reconciled_count = 0
    notes: list[str] = []
    seen_keys: set[tuple[UUID, tuple[UUID, ...]]] = set()

    for candidate in llm_output.findings:
        if not candidate.violation_detected:
            continue

        spec = specs_by_policy_id.get(candidate.policy_id)
        if spec is None or candidate.policy_version_id != spec.policy_version_id:
            rejected_count += 1
            notes.append(
                f"Rejected AI candidate referencing unknown/mismatched policy ({candidate.policy_id}, {candidate.policy_version_id})."
            )
            continue

        if candidate.category.value != spec.category:
            rejected_count += 1
            notes.append(
                f"Rejected AI candidate for policy {spec.code}: category '{candidate.category.value}' mismatched '{spec.category}'."
            )
            continue

        valid_evidence: list[RuleEvidence] = []
        had_invalid_turn = False
        seen_turn_ids: set[UUID] = set()
        for tid in candidate.evidence_turn_ids:
            turn = context.turns_by_id.get(tid)
            if turn is None:
                had_invalid_turn = True
                continue
            if tid in seen_turn_ids:
                continue
            seen_turn_ids.add(tid)
            valid_evidence.append(
                RuleEvidence(
                    conversation_turn_id=turn.id,
                    turn_number=turn.turn_number,
                    evidence_text=safe_excerpt(turn.raw_text),
                    evidence_type=EvidenceType.AI_SEMANTIC_EVIDENCE.value,
                )
            )

        # Invariant: Never accept AI findings without valid same-conversation evidence turns.
        if not valid_evidence:
            rejected_count += 1
            notes.append(
                f"Rejected AI candidate for policy {spec.code}: missing or invalid evidence turn references."
            )
            continue

        sorted_turn_ids = tuple(sorted((ev.conversation_turn_id for ev in valid_evidence), key=str))
        dedup_tuple = (spec.policy_id, sorted_turn_ids)
        if dedup_tuple in seen_keys:
            continue
        seen_keys.add(dedup_tuple)

        # Reconcile against deterministic findings without overriding or duplicating them.
        det_matches = triggered_det_by_policy.get(spec.policy_id, [])
        overlapping_det = any(
            set(det.evidence_turn_ids) & set(sorted_turn_ids)
            or det.severity == "critical"
            for det in det_matches
        )
        if overlapping_det:
            reconciled_count += 1
            notes.append(
                f"AI candidate for policy {spec.code} reconciled with existing deterministic finding; deterministic finding preserved."
            )
            continue

        # AI can NEVER mark a finding VERIFIED automatically.
        uncertainty = candidate.uncertainty_reason.strip() if candidate.uncertainty_reason else None
        needs_review = (
            candidate.confidence_score < min_confidence_threshold
            or bool(uncertainty)
            or had_invalid_turn
            or candidate.recommended_review_action
            in (RecommendedReviewAction.HUMAN_REVIEW, RecommendedReviewAction.ESCALATE)
        )
        status = FindingStatus.REVIEW_REQUIRED.value if needs_review else FindingStatus.SUSPECTED.value

        if had_invalid_turn and not uncertainty:
            uncertainty = "One or more model-cited turn IDs were invalid and excluded during verification."

        accepted.append(
            VerifiedAICandidate(
                policy_id=spec.policy_id,
                policy_version_id=spec.policy_version_id,
                rule_id=candidate.rule_id or spec.rule_id,
                severity=candidate.severity.value,
                status=status,
                reason=candidate.explanation,
                confidence=round(float(candidate.confidence_score), 4),
                uncertainty_reason=uncertainty,
                recommended_review_action=candidate.recommended_review_action.value,
                evidence=tuple(valid_evidence),
            )
        )

    return ValidationAndReconciliationReport(
        accepted_candidates=tuple(accepted),
        rejected_invalid_candidates=rejected_count,
        reconciled_with_deterministic=reconciled_count,
        notes=tuple(notes),
    )
