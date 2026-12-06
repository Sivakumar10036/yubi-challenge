"""Deterministic rule evaluation engine package."""

from app.rules.base import BaseDeterministicRule, RuleEvidence, RuleResult
from app.rules.context import ConversationContext, NormalizedTurn, build_conversation_context
from app.rules.engine import ENGINE_VERSION, ActivePolicySpec, DeterministicRuleEngine, EngineEvaluationOutput
from app.rules.registry import RuleRegistry, rule_registry

__all__ = [
    "ActivePolicySpec",
    "BaseDeterministicRule",
    "ConversationContext",
    "DeterministicRuleEngine",
    "ENGINE_VERSION",
    "EngineEvaluationOutput",
    "NormalizedTurn",
    "RuleEvidence",
    "RuleRegistry",
    "RuleResult",
    "build_conversation_context",
    "rule_registry",
]
