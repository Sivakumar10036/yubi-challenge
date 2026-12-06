"""Context-aware deterministic rule for missing mandatory call disclosures."""

import re
from typing import Any
from uuid import UUID

from app.models.finding import DetectionMethod, EvidenceType, FindingStatus
from app.models.policy import PolicyCategory
from app.rules.base import BaseDeterministicRule, RuleEvidence, RuleResult
from app.rules.context import ConversationContext
from app.rules.implementations.common import safe_excerpt
from app.rules.validators import validate_regex_list

DEFAULT_DISCLOSURE_PATTERNS = [
    r"\b(?:this\s+call\s+(?:is|may\s+be)\s+(?:recorded|monitored)|recorded\s+line|quality\s+and\s+training)\b",
]

DEFAULT_REGULATED_TOPIC_PATTERNS = [
    r"\b(?:loan\s+application|interest\s+rate|apr|account\s+balance|payment\s+plan|credit\s+card|ssn|social\s+security)\b",
]


class RequiredDisclosureRule(BaseDeterministicRule):
    """Verifies mandatory recording/compliance disclosures before regulated discussion."""

    rule_id = "required_disclosure"
    default_category = PolicyCategory.DISCLOSURE_VIOLATION.value
    default_config = {
        "disclosure_patterns": DEFAULT_DISCLOSURE_PATTERNS,
        "regulated_topic_patterns": DEFAULT_REGULATED_TOPIC_PATTERNS,
        "require_only_on_regulated_topics": True,
    }

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        merged = {**self.default_config, **config}
        return {
            "disclosure_patterns": validate_regex_list(
                merged.get("disclosure_patterns", DEFAULT_DISCLOSURE_PATTERNS),
                "disclosure_patterns",
            ),
            "regulated_topic_patterns": validate_regex_list(
                merged.get("regulated_topic_patterns", DEFAULT_REGULATED_TOPIC_PATTERNS),
                "regulated_topic_patterns",
            ),
            "require_only_on_regulated_topics": bool(
                merged.get("require_only_on_regulated_topics", True)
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

        if context.metadata.get("disclosure_completed_ivr") is True:
            return self.non_triggered(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                severity=severity,
                reason="Mandatory disclosure completed in IVR prior to agent handoff.",
            )

        explicitly_required = context.metadata.get("requires_recording_disclosure") is True
        first_regulated_turn = None
        first_disclosure_turn = None

        for turn in context.turns:
            if turn.speaker in ("agent", "system") and first_disclosure_turn is None:
                if any(re.search(pat, turn.normalized_text, re.IGNORECASE) for pat in cfg["disclosure_patterns"]):
                    first_disclosure_turn = turn

            if turn.speaker == "agent" and first_regulated_turn is None:
                if any(
                    re.search(pat, turn.normalized_text, re.IGNORECASE)
                    for pat in cfg["regulated_topic_patterns"]
                ):
                    first_regulated_turn = turn

        if cfg["require_only_on_regulated_topics"] and not explicitly_required and first_regulated_turn is None:
            return self.non_triggered(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                severity=severity,
                reason="No regulated topic discussed and metadata does not require disclosure.",
            )

        if first_disclosure_turn is not None:
            if first_regulated_turn is None or first_disclosure_turn.turn_number <= first_regulated_turn.turn_number:
                return self.non_triggered(
                    rule_id=self.rule_id,
                    policy_id=policy_id,
                    policy_version_id=policy_version_id,
                    severity=severity,
                    reason="Required disclosure was delivered in time.",
                )

        anchor_turn = first_regulated_turn or next(
            (t for t in context.turns if t.speaker == "agent"),
            context.turns[0] if context.turns else None,
        )
        if anchor_turn is None:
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
            reason=(
                f"Mandatory call recording/monitoring disclosure missing prior to turn {anchor_turn.turn_number} "
                "and not marked completed in IVR metadata."
            ),
            evidence=(
                RuleEvidence(
                    conversation_turn_id=anchor_turn.id,
                    turn_number=anchor_turn.turn_number,
                    evidence_text=safe_excerpt(anchor_turn.raw_text),
                    evidence_type=EvidenceType.MISSING_DISCLOSURE_CONTEXT.value,
                ),
            ),
            detection_method=DetectionMethod.DETERMINISTIC.value,
            confidence=1.0,
        )
