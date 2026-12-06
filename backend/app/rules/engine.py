"""Deterministic rule evaluation engine (zero LLM involvement)."""

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.models.policy import Policy
from app.rules.base import RuleResult
from app.rules.context import ConversationContext
from app.rules.registry import RuleRegistry, rule_registry
from app.rules.validators import validate_rule_result

ENGINE_VERSION = "deterministic-v1"


@dataclass(frozen=True)
class ActivePolicySpec:
    """Pinned active policy + exact PolicyVersion snapshot used for evaluation."""

    policy_id: UUID
    policy_version_id: UUID
    version_number: int
    code: str
    category: str
    severity: str
    rule_id: str
    rule_configuration: dict[str, Any]
    config_checksum: str


@dataclass(frozen=True)
class EngineEvaluationOutput:
    """Complete deterministic engine output for a single run."""

    engine_version: str
    run_fingerprint: str
    policy_snapshot: list[dict[str, Any]]
    rules_evaluated_count: int
    results: tuple[RuleResult, ...]
    triggered_results: tuple[RuleResult, ...]
    deterministic_latency_ms: int


def build_active_policy_specs(policies: list[Policy]) -> list[ActivePolicySpec]:
    """Extract deterministic, sorted ActivePolicySpec list ignoring inactive policies."""
    specs: list[ActivePolicySpec] = []
    for policy in sorted(policies, key=lambda p: str(p.id)):
        if not policy.is_active or policy.current_version is None:
            continue
        ver = policy.current_version
        specs.append(
            ActivePolicySpec(
                policy_id=policy.id,
                policy_version_id=ver.id,
                version_number=ver.version_number,
                code=policy.code,
                category=ver.category,
                severity=ver.severity,
                rule_id=ver.rule_id,
                rule_configuration=dict(ver.rule_configuration),
                config_checksum=ver.config_checksum,
            )
        )
    return specs


def compute_run_fingerprint(
    *,
    conversation_id: UUID,
    conversation_fingerprint: str,
    policy_specs: list[ActivePolicySpec],
    engine_version: str = ENGINE_VERSION,
) -> str:
    """Compute stable SHA-256 fingerprint identifying (conversation, policy_versions, engine)."""
    canonical = {
        "conversation_id": str(conversation_id),
        "conversation_fingerprint": conversation_fingerprint,
        "engine_version": engine_version,
        "policies": [
            {
                "policy_id": str(spec.policy_id),
                "policy_version_id": str(spec.policy_version_id),
                "config_checksum": spec.config_checksum,
            }
            for spec in sorted(policy_specs, key=lambda item: str(item.policy_id))
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class DeterministicRuleEngine:
    """Executes deterministic rules reproducibly against a normalized ConversationContext."""

    def __init__(self, registry: RuleRegistry = rule_registry) -> None:
        self.registry = registry

    def evaluate(
        self,
        context: ConversationContext,
        policy_specs: list[ActivePolicySpec],
    ) -> EngineEvaluationOutput:
        start = time.perf_counter()

        ordered_specs = sorted(policy_specs, key=lambda item: str(item.policy_id))
        run_fingerprint = compute_run_fingerprint(
            conversation_id=context.conversation_id,
            conversation_fingerprint=context.fingerprint,
            policy_specs=ordered_specs,
            engine_version=ENGINE_VERSION,
        )

        snapshot = [
            {
                "policy_id": str(spec.policy_id),
                "policy_version_id": str(spec.policy_version_id),
                "version_number": spec.version_number,
                "code": spec.code,
                "rule_id": spec.rule_id,
                "config_checksum": spec.config_checksum,
            }
            for spec in ordered_specs
        ]

        results: list[RuleResult] = []
        for spec in ordered_specs:
            rule = self.registry.get(spec.rule_id)
            result = rule.evaluate(
                context,
                policy_id=spec.policy_id,
                policy_version_id=spec.policy_version_id,
                severity=spec.severity,
                config=spec.rule_configuration,
            )
            validated = validate_rule_result(result, context)
            results.append(validated)

        latency_ms = max(0, int(round((time.perf_counter() - start) * 1000)))
        triggered = tuple(r for r in results if r.triggered)

        return EngineEvaluationOutput(
            engine_version=ENGINE_VERSION,
            run_fingerprint=run_fingerprint,
            policy_snapshot=snapshot,
            rules_evaluated_count=len(results),
            results=tuple(results),
            triggered_results=triggered,
            deterministic_latency_ms=latency_ms,
        )
