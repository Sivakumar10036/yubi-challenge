"""Base interfaces and structured outputs for deterministic rules."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.models.finding import DetectionMethod, EvidenceType, FindingStatus
from app.rules.context import ConversationContext


@dataclass(frozen=True)
class RuleEvidence:
    """Turn-grounded evidence item produced by a deterministic rule."""

    conversation_turn_id: UUID
    turn_number: int
    evidence_text: str
    evidence_type: str = EvidenceType.TURN_QUOTE.value


@dataclass(frozen=True)
class RuleResult:
    """Structured deterministic rule evaluation result."""

    rule_id: str
    policy_id: UUID
    policy_version_id: UUID
    triggered: bool
    severity: str
    status: str
    reason: str
    evidence: tuple[RuleEvidence, ...] = field(default_factory=tuple)
    detection_method: str = DetectionMethod.DETERMINISTIC.value
    confidence: float = 1.0

    @property
    def evidence_turn_ids(self) -> list[UUID]:
        return [item.conversation_turn_id for item in self.evidence]


class BaseDeterministicRule(ABC):
    """Abstract interface implemented by all deterministic compliance rules."""

    rule_id: str
    default_category: str
    default_config: dict[str, Any] = {}

    @abstractmethod
    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize rule_configuration before persistence."""

    @abstractmethod
    def evaluate(
        self,
        context: ConversationContext,
        *,
        policy_id: UUID,
        policy_version_id: UUID,
        severity: str,
        config: dict[str, Any],
    ) -> RuleResult:
        """Evaluate normalized conversation context deterministically."""

    @staticmethod
    def non_triggered(
        *,
        rule_id: str,
        policy_id: UUID,
        policy_version_id: UUID,
        severity: str,
        reason: str = "No violation detected.",
    ) -> RuleResult:
        return RuleResult(
            rule_id=rule_id,
            policy_id=policy_id,
            policy_version_id=policy_version_id,
            triggered=False,
            severity=severity,
            status=FindingStatus.DETECTED.value,
            reason=reason,
            evidence=(),
            detection_method=DetectionMethod.DETERMINISTIC.value,
            confidence=1.0,
        )
