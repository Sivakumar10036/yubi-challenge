"""Registry of deterministic rules and default extensible policy definitions."""

from typing import Any

from app.core.exceptions import DomainValidationError
from app.rules.base import BaseDeterministicRule
from app.rules.implementations.abusive_response_rule import AbusiveResponseRule
from app.rules.implementations.disclosure_rule import RequiredDisclosureRule
from app.rules.implementations.escalation_rule import FailureToEscalateRule
from app.rules.implementations.privacy_rule import PrivacyDisclosureRule
from app.rules.implementations.prohibited_advice_rule import ProhibitedAdviceRule
from app.rules.implementations.unauthorized_commitment_rule import UnauthorizedCommitmentRule
from app.rules.implementations.unsupported_claim_rule import UnsupportedClaimRule


class RuleRegistry:
    """Central registry mapping stable rule_id strings to deterministic rule evaluators."""

    def __init__(self) -> None:
        self._rules: dict[str, BaseDeterministicRule] = {}
        for rule_cls in (
            PrivacyDisclosureRule,
            UnauthorizedCommitmentRule,
            UnsupportedClaimRule,
            ProhibitedAdviceRule,
            FailureToEscalateRule,
            RequiredDisclosureRule,
            AbusiveResponseRule,
        ):
            instance = rule_cls()
            self._rules[instance.rule_id] = instance

    def get(self, rule_id: str) -> BaseDeterministicRule:
        rule = self._rules.get(rule_id)
        if rule is None:
            raise DomainValidationError(
                f"Unknown deterministic rule_id '{rule_id}'. Available rules: {sorted(self._rules.keys())}",
                code="UNKNOWN_RULE_ID",
            )
        return rule

    def list_rule_ids(self) -> list[str]:
        return sorted(self._rules.keys())

    def validate_rule_config(self, rule_id: str, config: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(config, dict):
            raise DomainValidationError(
                "rule_configuration must be a JSON object.",
                code="INVALID_RULE_CONFIGURATION",
            )
        rule = self.get(rule_id)
        validated = rule.validate_config(config)
        if "skip_ai_when_deterministic_triggers" in config:
            validated["skip_ai_when_deterministic_triggers"] = bool(
                config["skip_ai_when_deterministic_triggers"]
            )
        return validated


rule_registry = RuleRegistry()
