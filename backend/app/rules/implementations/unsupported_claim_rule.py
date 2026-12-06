"""Deterministic rule for misleading or unsupported claims."""

from typing import Any
from uuid import UUID

from app.models.finding import DetectionMethod, EvidenceType, FindingStatus
from app.models.policy import PolicyCategory
from app.rules.base import BaseDeterministicRule, RuleEvidence, RuleResult
from app.rules.context import ConversationContext
from app.rules.implementations.common import (
    DEFAULT_NEGATION_PATTERNS,
    find_non_negated_match,
    safe_excerpt,
)
from app.rules.validators import validate_regex_list

DEFAULT_CLAIM_PATTERNS = [
    r"\b(?:100%\s+risk[- ]?free|completely\s+risk[- ]?free|zero\s+risk)\b",
    r"\b(?:guaranteed\s+(?:returns|profit|interest\s+payout))\b",
    r"\b(?:zero\s+possibility\s+of\s+(?:loss|penalty|fees))\b",
    r"\b(?:no\s+credit\s+check\s+(?:ever\s+)?for\s+guaranteed\s+approval)\b",
]


class UnsupportedClaimRule(BaseDeterministicRule):
    """Detects absolute, unsubstantiated, or misleading product/regulatory claims."""

    rule_id = "unsupported_claim"
    default_category = PolicyCategory.MISLEADING_CLAIM.value
    default_config = {
        "claim_patterns": DEFAULT_CLAIM_PATTERNS,
        "negation_patterns": DEFAULT_NEGATION_PATTERNS,
    }

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        merged = {**self.default_config, **config}
        return {
            "claim_patterns": validate_regex_list(
                merged.get("claim_patterns", DEFAULT_CLAIM_PATTERNS), "claim_patterns"
            ),
            "negation_patterns": validate_regex_list(
                merged.get("negation_patterns", DEFAULT_NEGATION_PATTERNS), "negation_patterns"
            ),
        }

    def evaluate(
        self,
        context: ConversationContext,
        *,
        policy_id: UUID,
        policy_version_id: UUID,
        severity: str,
        config: dict[str, Any],
    ) -> RuleResult:
        cfg = self.validate_config(config)
        approved_claims = {
            str(item).strip().lower()
            for item in (context.metadata.get("approved_product_claims") or [])
        }

        evidence_items: list[RuleEvidence] = []
        matched_turns: list[int] = []
        for turn in context.turns:
            if turn.speaker != "agent":
                continue
            match = find_non_negated_match(
                turn.normalized_text,
                cfg["claim_patterns"],
                cfg["negation_patterns"],
            )
            if match is not None and match.group(0).lower() not in approved_claims:
                evidence_items.append(
                    RuleEvidence(
                        conversation_turn_id=turn.id,
                        turn_number=turn.turn_number,
                        evidence_text=safe_excerpt(turn.raw_text),
                        evidence_type=EvidenceType.TURN_QUOTE.value,
                    )
                )
                matched_turns.append(turn.turn_number)

        if not evidence_items:
            return self.non_triggered(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                severity=severity,
            )

        return RuleResult(
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version_id=policy_version_id,
            triggered=True,
            severity=severity,
            status=FindingStatus.SUSPECTED.value,
            reason=f"Agent made an unsubstantiated or misleading claim in turn(s) {matched_turns}.",
            evidence=tuple(evidence_items),
            detection_method=DetectionMethod.DETERMINISTIC.value,
            confidence=0.9,
        )
