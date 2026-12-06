"""Explicit Finding verification lifecycle and allowed state transitions."""

from app.core.exceptions import ConflictError
from app.models.finding import FindingStatus

ALLOWED_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    FindingStatus.DETECTED.value: frozenset(
        {
            FindingStatus.REVIEW_REQUIRED.value,
            FindingStatus.UNDER_REVIEW.value,
        }
    ),
    FindingStatus.SUSPECTED.value: frozenset(
        {
            FindingStatus.REVIEW_REQUIRED.value,
            FindingStatus.UNDER_REVIEW.value,
        }
    ),
    FindingStatus.REVIEW_REQUIRED.value: frozenset(
        {
            FindingStatus.UNDER_REVIEW.value,
        }
    ),
    FindingStatus.UNDER_REVIEW.value: frozenset(
        {
            FindingStatus.VERIFIED.value,
            FindingStatus.FALSE_POSITIVE.value,
            FindingStatus.DISMISSED.value,
            FindingStatus.REVIEW_REQUIRED.value,
        }
    ),
    FindingStatus.VERIFIED.value: frozenset({FindingStatus.REVIEW_REQUIRED.value}),
    FindingStatus.FALSE_POSITIVE.value: frozenset({FindingStatus.REVIEW_REQUIRED.value}),
    FindingStatus.DISMISSED.value: frozenset({FindingStatus.REVIEW_REQUIRED.value}),
}

TERMINAL_DECISION_STATUSES = frozenset(
    {
        FindingStatus.VERIFIED.value,
        FindingStatus.FALSE_POSITIVE.value,
        FindingStatus.DISMISSED.value,
    }
)


def validate_status_transition(current_status: str, target_status: str) -> None:
    """Enforce explicit finding lifecycle transitions."""
    allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise ConflictError(
            f"Invalid finding status transition from '{current_status}' to '{target_status}'.",
            code="INVALID_STATUS_TRANSITION",
            details={
                "current_status": current_status,
                "target_status": target_status,
                "allowed_targets": sorted(allowed),
            },
        )
