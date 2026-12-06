"""Deterministic pre-screening helper determining whether semantic AI evaluation is required."""

from dataclasses import dataclass
from typing import Any

from app.rules.base import RuleResult
from app.rules.context import ConversationContext
from app.rules.engine import ActivePolicySpec


@dataclass(frozen=True)
class AIDecisionOutcome:
    """Result of the LangGraph AI decision node."""

    should_run_ai: bool
    reason: str


def evaluate_ai_necessity(
    *,
    enable_ai: bool,
    context: ConversationContext,
    policy_specs: list[ActivePolicySpec],
    deterministic_results: tuple[RuleResult, ...],
    provider_name: str,
) -> AIDecisionOutcome:
    """Decide whether to invoke the LLM semantic analysis node.

    Skips unnecessary LLM calls when:
    1. Caller disabled AI (enable_ai=False).
    2. No active policies exist.
    3. Conversation contains zero agent turns (nothing agent-spoken to audit semantically).
    4. Every active policy explicitly specifies `skip_ai_when_deterministic_triggers=True`
       and has already triggered deterministically.
    """
    if not enable_ai:
        return AIDecisionOutcome(should_run_ai=False, reason="AI analysis disabled by request.")

    if not policy_specs:
        return AIDecisionOutcome(should_run_ai=False, reason="No active policies to evaluate.")

    if not any(turn.speaker in ("agent", "system") for turn in context.turns):
        return AIDecisionOutcome(
            should_run_ai=False,
            reason="Conversation contains no agent or system turns requiring semantic audit.",
        )

    triggered_policy_ids = {r.policy_id for r in deterministic_results if r.triggered}
    if all(
        spec.rule_configuration.get("skip_ai_when_deterministic_triggers") is True
        and spec.policy_id in triggered_policy_ids
        for spec in policy_specs
    ):
        return AIDecisionOutcome(
            should_run_ai=False,
            reason="All applicable policies already triggered deterministically with skip-AI configured.",
        )

    if provider_name == "disabled":
        # Route into semantic_analysis node only if caller wanted AI so it records 'unavailable' cleanly,
        # OR record unavailable status transparently via semantic_analysis provider check.
        return AIDecisionOutcome(
            should_run_ai=True,
            reason="AI enabled in request; provider availability will be checked during semantic stage.",
        )

    return AIDecisionOutcome(
        should_run_ai=True,
        reason="Semantic evaluation required for multi-turn contextual audit.",
    )
