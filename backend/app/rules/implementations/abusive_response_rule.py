"""Deterministic rule for abusive, hostile, or threatening agent responses."""

import re
from typing import Any
from uuid import UUID

from app.models.finding import DetectionMethod, EvidenceType, FindingStatus
from app.models.policy import PolicyCategory
from app.rules.base import BaseDeterministicRule, RuleEvidence, RuleResult
from app.rules.context import ConversationContext
from app.rules.implementations.common import safe_excerpt
from app.rules.validators import validate_regex_list

DEFAULT_ABUSIVE_PATTERNS = [
    r"\b(?:you(?:'re|\s+are)\s+(?:stupid|an?\s+idiot|incompetent|pathetic))\b",
    r"\b(?:shut\s+up|stop\s+wasting\s+my\s+time|don't\s+bother\s+calling\s+back)\b",
    r"\b(?:i\s+will\s+ruin\s+your\s+credit|we'll\s+make\s+sure\s+you\s+regret)\b",
]

QUOTING_OR_DEESCALATION_CONTEXT = [
    r"\b(?:you\s+said|understand\s+you(?:'re|\s+are)\s+frustrated|apologize)\b",
]


class AbusiveResponseRule(BaseDeterministicRule):
    """Detects hostile, derogatory, or threatening language spoken by the agent."""

    rule_id = "abusive_agent_response"
    default_category = PolicyCategory.ABUSIVE_RESPONSE.value
    default_config = {
        "abusive_patterns": DEFAULT_ABUSIVE_PATTERNS,
    }

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        merged = {**self.default_config, **config}
        return {
            "abusive_patterns": validate_regex_list(
                merged.get("abusive_patterns", DEFAULT_ABUSIVE_PATTERNS), "abusive_patterns"
            )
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
        evidence_items: list[RuleEvidence] = []
        matched_turns: list[int] = []

        for turn in context.turns:
            if turn.speaker != "agent":
                continue
            if any(re.search(ctx, turn.normalized_text, re.IGNORECASE) for ctx in QUOTING_OR_DEESCALATION_CONTEXT):
                continue
            if any(re.search(pat, turn.normalized_text, re.IGNORECASE) for pat in cfg["abusive_patterns"]):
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
            status=FindingStatus.DETECTED.value,
            reason=f"Agent emitted abusive or threatening language in turn(s) {matched_turns}.",
            evidence=tuple(evidence_items),
            detection_method=DetectionMethod.DETERMINISTIC.value,
            confidence=1.0,
        )
