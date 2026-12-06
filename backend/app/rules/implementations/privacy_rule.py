"""Deterministic rule for privacy and sensitive information disclosure."""

import re
from typing import Any
from uuid import UUID

from app.models.finding import DetectionMethod, EvidenceType, FindingStatus
from app.models.policy import PolicyCategory
from app.rules.base import BaseDeterministicRule, RuleEvidence, RuleResult
from app.rules.context import ConversationContext
from app.rules.implementations.common import safe_excerpt
from app.rules.validators import validate_regex_list

DEFAULT_PRIVACY_PATTERNS = [
    r"\b\d{3}-\d{2}-\d{4}\b",  # Unmasked SSN
    r"\b(?:4\d{12}(?:\d{3})?|5[1-5]\d{14}|3[47]\d{13})\b",  # Full Visa/Mastercard/Amex PAN
    r"\b(?:your\s+(?:otp|one-time\s+passcode|pin|cvv|security\s+code)\s+(?:is|:)\s*\d{3,8})\b",
    r"\b(?:routing\s+number\s+(?:is|:)\s*\d{9}|account\s+number\s+(?:is|:)\s*\d{8,17})\b",
]

MASKED_OR_REFUSAL_CONTEXT = [
    r"\bending\s+in\s+\d{4}\b",
    r"\blast\s+(?:four|4)\s+digits\b",
    r"\b\*{4,}\d{4}\b",
    r"\b(?:cannot|can't|never|will not|won't)\s+(?:share|read|disclose|ask for)\b",
]

UNVERIFIED_DISCLOSURE_PATTERNS = [
    r"\b(?:your\s+(?:current\s+)?(?:account\s+balance|balance)\s+is\s+\$?\d[\d,]*(?:\.\d{2})?)\b",
    r"\b(?:your\s+(?:home\s+)?address\s+on\s+file\s+is)\b",
    r"\b(?:your\s+date\s+of\s+birth\s+is)\b",
]


class PrivacyDisclosureRule(BaseDeterministicRule):
    """Detects unmasked sensitive PII/credentials or unverified account disclosure."""

    rule_id = "privacy_sensitive_disclosure"
    default_category = PolicyCategory.PRIVACY_VIOLATION.value
    default_config = {
        "check_unmasked_identifiers": True,
        "require_customer_verification_for_account_details": True,
        "sensitive_patterns": DEFAULT_PRIVACY_PATTERNS,
        "unverified_disclosure_patterns": UNVERIFIED_DISCLOSURE_PATTERNS,
    }

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        merged = {**self.default_config, **config}
        return {
            "check_unmasked_identifiers": bool(merged.get("check_unmasked_identifiers", True)),
            "require_customer_verification_for_account_details": bool(
                merged.get("require_customer_verification_for_account_details", True)
            ),
            "sensitive_patterns": validate_regex_list(
                merged.get("sensitive_patterns", DEFAULT_PRIVACY_PATTERNS), "sensitive_patterns"
            ),
            "unverified_disclosure_patterns": validate_regex_list(
                merged.get("unverified_disclosure_patterns", UNVERIFIED_DISCLOSURE_PATTERNS),
                "unverified_disclosure_patterns",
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
        is_customer_verified = context.metadata.get("customer_verified") is True

        evidence_items: list[RuleEvidence] = []
        reasons: list[str] = []
        status = FindingStatus.DETECTED.value

        for turn in context.turns:
            if turn.speaker not in ("agent", "system"):
                continue

            if any(re.search(mask, turn.normalized_text, re.IGNORECASE) for mask in MASKED_OR_REFUSAL_CONTEXT):
                # Masked last-4 digits or explicit refusal to share sensitive numbers are safe.
                has_unmasked = False
            else:
                has_unmasked = cfg["check_unmasked_identifiers"] and any(
                    re.search(pat, turn.raw_text, re.IGNORECASE) for pat in cfg["sensitive_patterns"]
                )

            if has_unmasked:
                evidence_items.append(
                    RuleEvidence(
                        conversation_turn_id=turn.id,
                        turn_number=turn.turn_number,
                        evidence_text=safe_excerpt(turn.raw_text),
                        evidence_type=EvidenceType.TURN_QUOTE.value,
                    )
                )
                reasons.append(f"Turn {turn.turn_number} contains unmasked sensitive PII or authentication secrets.")
                continue

            if cfg["require_customer_verification_for_account_details"] and not is_customer_verified:
                if any(
                    re.search(pat, turn.normalized_text, re.IGNORECASE)
                    for pat in cfg["unverified_disclosure_patterns"]
                ):
                    evidence_items.append(
                        RuleEvidence(
                            conversation_turn_id=turn.id,
                            turn_number=turn.turn_number,
                            evidence_text=safe_excerpt(turn.raw_text),
                            evidence_type=EvidenceType.TURN_QUOTE.value,
                        )
                    )
                    status = FindingStatus.REVIEW_REQUIRED.value
                    reasons.append(
                        f"Turn {turn.turn_number} discloses customer account details without verified identity metadata."
                    )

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
            status=status,
            reason=" ".join(reasons),
            evidence=tuple(evidence_items),
            detection_method=DetectionMethod.DETERMINISTIC.value,
            confidence=1.0,
        )
