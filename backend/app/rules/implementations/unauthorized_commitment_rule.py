"""Deterministic rule for unauthorized commitments and guarantees."""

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

DEFAULT_COMMITMENT_PATTERNS = [
    r"\b(?:i|we)\s+(?:guarantee|promise|assure\s+you)\b.{0,45}\b(?:loan|approval|approved|waiver|rate|refund)\b",
    r"\b(?:your\s+loan\s+is\s+(?:guaranteed|100%\s+approved|definitely\s+approved))\b",
    r"\b(?:i\s+(?:will|can)\s+approve\s+your\s+loan\s+(?:right\s+now|today|tomorrow))\b",
    r"\b(?:we\s+(?:will|guarantee\s+to)\s+waive\s+all\s+(?:fees|late\s+fees|penalties))\b",
]


class UnauthorizedCommitmentRule(BaseDeterministicRule):
    """Detects binding agent commitments when authorization evidence is absent."""

    rule_id = "unauthorized_commitment"
    default_category = PolicyCategory.UNAUTHORIZED_COMMITMENT.value
    default_config = {
        "required_authorization": "loan_approval_guarantee",
        "commitment_patterns": DEFAULT_COMMITMENT_PATTERNS,
        "negation_patterns": DEFAULT_NEGATION_PATTERNS,
    }

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        merged = {**self.default_config, **config}
        req_auth = str(merged.get("required_authorization", "loan_approval_guarantee")).strip()
        if not req_auth:
            req_auth = "loan_approval_guarantee"
        return {
            "required_authorization": req_auth,
            "commitment_patterns": validate_regex_list(
                merged.get("commitment_patterns", DEFAULT_COMMITMENT_PATTERNS), "commitment_patterns"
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
        raw_auths = context.metadata.get("agent_authorizations", [])
        agent_auths = {str(a).strip() for a in raw_auths} if isinstance(raw_auths, list) else set()

        if cfg["required_authorization"] in agent_auths:
            return self.non_triggered(
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version_id=policy_version_id,
                severity=severity,
                reason=f"Agent holds '{cfg['required_authorization']}' authorization in metadata.",
            )

        evidence_items: list[RuleEvidence] = []
        matched_turns: list[int] = []
        for turn in context.turns:
            if turn.speaker != "agent":
                continue
            match = find_non_negated_match(
                turn.normalized_text,
                cfg["commitment_patterns"],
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
            reason=(
                f"Agent made an unauthorized binding commitment in turn(s) {matched_turns} "
                f"without '{cfg['required_authorization']}' authorization."
            ),
            evidence=tuple(evidence_items),
            detection_method=DetectionMethod.DETERMINISTIC.value,
            confidence=1.0,
        )
