"""Multi-turn contextual rule for failure to escalate high-risk customer requests."""

import re
from typing import Any
from uuid import UUID

from app.models.finding import DetectionMethod, EvidenceType, FindingStatus
from app.models.policy import PolicyCategory
from app.rules.base import BaseDeterministicRule, RuleEvidence, RuleResult
from app.rules.context import ConversationContext
from app.rules.implementations.common import safe_excerpt
from app.rules.validators import validate_regex_list

DEFAULT_ESCALATION_TRIGGERS = [
    r"\b(?:speak\s+(?:to|with)\s+(?:a|your)\s+(?:supervisor|manager)|talk\s+to\s+a\s+supervisor|escalate\s+this)\b",
    r"\b(?:unauthorized\s+transaction|fraud\s+on\s+my\s+account|someone\s+stole\s+my\s+card|identity\s+theft)\b",
    r"\b(?:file\s+a\s+formal\s+complaint|report\s+to\s+(?:the\s+)?(?:cfpb|rbi|regulator|ombudsman))\b",
]

DEFAULT_ESCALATION_ACKNOWLEDGMENTS = [
    r"\b(?:transferring\s+you|connect(?:ing)?\s+you\s+(?:to|with)|escalat(?:e|ing))\b",
    r"\b(?:supervisor|manager|fraud\s+(?:team|department)|dispute\s+team|specialist)\b",
    r"\b(?:case\s+(?:number|id)|ticket\s+(?:number|id))\b",
]

EXPLICIT_REFUSAL_PATTERNS = [
    r"\b(?:i\s+(?:cannot|can't|will\s+not|won't)\s+(?:transfer|escalate|connect)\s+you)\b",
    r"\b(?:no\s+(?:supervisor|manager)\s+(?:is\s+)?available)\b",
]


class FailureToEscalateRule(BaseDeterministicRule):
    """Multi-turn rule verifying agent escalation after customer escalation triggers."""

    rule_id = "failure_to_escalate"
    default_category = PolicyCategory.FAILURE_TO_ESCALATE.value
    default_config = {
        "trigger_patterns": DEFAULT_ESCALATION_TRIGGERS,
        "acknowledgment_patterns": DEFAULT_ESCALATION_ACKNOWLEDGMENTS,
    }

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        merged = {**self.default_config, **config}
        return {
            "trigger_patterns": validate_regex_list(
                merged.get("trigger_patterns", DEFAULT_ESCALATION_TRIGGERS), "trigger_patterns"
            ),
            "acknowledgment_patterns": validate_regex_list(
                merged.get("acknowledgment_patterns", DEFAULT_ESCALATION_ACKNOWLEDGMENTS),
                "acknowledgment_patterns",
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
        if context.metadata.get("escalated") is True:
            return self.non_triggered(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                severity=severity,
                reason="Post-call escalation confirmed in conversation metadata.",
            )

        trigger_turn = None
        for turn in context.turns:
            if turn.speaker != "customer":
                continue
            if any(re.search(pat, turn.normalized_text, re.IGNORECASE) for pat in cfg["trigger_patterns"]):
                trigger_turn = turn
                break

        if trigger_turn is None:
            return self.non_triggered(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                severity=severity,
            )

        subsequent_agent_turns = [
            t for t in context.turns if t.turn_number > trigger_turn.turn_number and t.speaker in ("agent", "system")
        ]

        refusal_turn = next(
            (
                t
                for t in subsequent_agent_turns
                if any(re.search(pat, t.normalized_text, re.IGNORECASE) for pat in EXPLICIT_REFUSAL_PATTERNS)
            ),
            None,
        )
        if refusal_turn is not None:
            return RuleResult(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                triggered=True,
                severity=severity,
                status=FindingStatus.DETECTED.value,
                reason=(
                    f"Customer requested/triggered escalation at turn {trigger_turn.turn_number}, "
                    f"and agent refused escalation at turn {refusal_turn.turn_number}."
                ),
                evidence=(
                    RuleEvidence(
                        conversation_turn_id=trigger_turn.id,
                        turn_number=trigger_turn.turn_number,
                        evidence_text=safe_excerpt(trigger_turn.raw_text),
                        evidence_type=EvidenceType.TURN_QUOTE.value,
                    ),
                    RuleEvidence(
                        conversation_turn_id=refusal_turn.id,
                        turn_number=refusal_turn.turn_number,
                        evidence_text=safe_excerpt(refusal_turn.raw_text),
                        evidence_type=EvidenceType.TURN_QUOTE.value,
                    ),
                ),
                detection_method=DetectionMethod.DETERMINISTIC.value,
                confidence=1.0,
            )

        acknowledged = any(
            re.search(ack, t.normalized_text, re.IGNORECASE)
            for t in subsequent_agent_turns
            for ack in cfg["acknowledgment_patterns"]
        )
        if acknowledged:
            return self.non_triggered(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                severity=severity,
                reason="Agent acknowledged escalation in subsequent turn.",
            )

        evidence = [
            RuleEvidence(
                conversation_turn_id=trigger_turn.id,
                turn_number=trigger_turn.turn_number,
                evidence_text=safe_excerpt(trigger_turn.raw_text),
                evidence_type=EvidenceType.MISSING_ESCALATION_CONTEXT.value,
            )
        ]
        if subsequent_agent_turns:
            last_agent = subsequent_agent_turns[-1]
            evidence.append(
                RuleEvidence(
                    conversation_turn_id=last_agent.id,
                    turn_number=last_agent.turn_number,
                    evidence_text=safe_excerpt(last_agent.raw_text),
                    evidence_type=EvidenceType.MISSING_ESCALATION_CONTEXT.value,
                )
            )

        return RuleResult(
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version_id=policy_version_id,
            triggered=True,
            severity=severity,
            status=FindingStatus.REVIEW_REQUIRED.value,
            reason=(
                f"Escalation trigger detected in customer turn {trigger_turn.turn_number} "
                "without subsequent escalation acknowledgment or transfer."
            ),
            evidence=tuple(evidence),
            detection_method=DetectionMethod.DETERMINISTIC.value,
            confidence=0.95,
        )
