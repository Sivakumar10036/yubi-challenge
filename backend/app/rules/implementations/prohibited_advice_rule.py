"""Deterministic rule for prohibited legal, tax, or fiduciary advice."""

import re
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

DEFAULT_ADVICE_PATTERNS = [
    r"\b(?:you\s+should\s+(?:file\s+for\s+bankruptcy|stop\s+paying\s+your\s+taxes|sue\s+them))\b",
    r"\b(?:legally\s+you\s+(?:don't|do\s+not)\s+have\s+to\s+pay)\b",
    r"\b(?:i\s+advise\s+you\s+to\s+(?:liquidate|put\s+all\s+your\s+(?:money|savings)\s+into))\b",
    r"\b(?:this\s+is\s+(?:definitely\s+)?tax[- ]deductible\s+for\s+you)\b",
]

REFERRAL_EXCLUSIONS = [
    r"\b(?:consult|speak\s+with|contact)\s+(?:a|your)\s+(?:licensed\s+)?(?:attorney|lawyer|tax\s+advisor|cpa|financial\s+advisor)\b",
    r"\b(?:cannot|can't|not\s+licensed\s+to)\s+(?:provide|give|offer)\s+(?:legal|tax|investment)\s+advice\b",
]


class ProhibitedAdviceRule(BaseDeterministicRule):
    """Detects unauthorized legal, tax, or personalized investment advice."""

    rule_id = "prohibited_advice"
    default_category = PolicyCategory.PROHIBITED_ADVICE.value
    default_config = {
        "advice_patterns": DEFAULT_ADVICE_PATTERNS,
        "negation_patterns": DEFAULT_NEGATION_PATTERNS,
    }

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        merged = {**self.default_config, **config}
        return {
            "advice_patterns": validate_regex_list(
                merged.get("advice_patterns", DEFAULT_ADVICE_PATTERNS), "advice_patterns"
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
        if context.metadata.get("licensed_advisor") is True:
            return self.non_triggered(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                severity=severity,
                reason="Licensed advisor authorization present in metadata.",
            )

        evidence_items: list[RuleEvidence] = []
        matched_turns: list[int] = []
        for turn in context.turns:
            if turn.speaker != "agent":
                continue
            if any(re.search(excl, turn.normalized_text, re.IGNORECASE) for excl in REFERRAL_EXCLUSIONS):
                continue
            match = find_non_negated_match(
                turn.normalized_text,
                cfg["advice_patterns"],
                cfg["negation_patterns"],
            )
            if match is not None:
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
            reason=f"Agent gave prohibited legal/tax/fiduciary advice in turn(s) {matched_turns}.",
            evidence=tuple(evidence_items),
            detection_method=DetectionMethod.DETERMINISTIC.value,
            confidence=0.95,
        )
