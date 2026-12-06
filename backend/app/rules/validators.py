"""Validation helpers for rule configurations and evaluated rule results."""

import re
from typing import Any

from app.core.exceptions import DomainValidationError
from app.models.finding import FindingStatus
from app.rules.base import RuleResult
from app.rules.context import ConversationContext

ALLOWED_DETERMINISTIC_STATUSES = frozenset(
    {
        FindingStatus.DETECTED.value,
        FindingStatus.SUSPECTED.value,
        FindingStatus.REVIEW_REQUIRED.value,
    }
)


def validate_regex_list(patterns: Any, field_name: str) -> list[str]:
    """Validate that a config field is a list of non-empty valid regex strings."""
    if not isinstance(patterns, list) or not all(isinstance(p, str) and p.strip() for p in patterns):
        raise DomainValidationError(
            f"'{field_name}' must be a list of non-empty pattern strings.",
            code="INVALID_RULE_CONFIGURATION",
        )
    cleaned: list[str] = []
    for pattern in patterns:
        try:
            re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise DomainValidationError(
                f"Invalid regex in '{field_name}': {pattern}",
                code="INVALID_RULE_CONFIGURATION",
            ) from exc
        cleaned.append(pattern.strip())
    return cleaned


def validate_rule_result(result: RuleResult, context: ConversationContext) -> RuleResult:
    """Enforce mandatory invariants on every rule result before persistence."""
    if not result.triggered:
        return result

    if result.status not in ALLOWED_DETERMINISTIC_STATUSES:
        raise DomainValidationError(
            f"Deterministic rule '{result.rule_id}' emitted disallowed status '{result.status}'.",
            code="INVALID_RULE_RESULT",
        )

    if not result.evidence:
        raise DomainValidationError(
            f"Rule '{result.rule_id}' triggered without supporting evidence references.",
            code="MISSING_EVIDENCE_REFERENCE",
        )

    for ev in result.evidence:
        turn = context.turns_by_id.get(ev.conversation_turn_id)
        if turn is None:
            raise DomainValidationError(
                f"Evidence turn '{ev.conversation_turn_id}' does not belong to conversation '{context.conversation_id}'.",
                code="CROSS_CONVERSATION_EVIDENCE",
            )
        if turn.turn_number != ev.turn_number:
            raise DomainValidationError(
                f"Evidence turn_number {ev.turn_number} mismatches turn {turn.turn_number}.",
                code="INVALID_EVIDENCE_REFERENCE",
            )
        if not ev.evidence_text or not ev.evidence_text.strip():
            raise DomainValidationError(
                "Evidence text must not be empty.",
                code="INVALID_EVIDENCE_REFERENCE",
            )

    return result
