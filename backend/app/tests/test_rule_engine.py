"""Deterministic rule engine accuracy, context-awareness, and versioning tests."""

from uuid import UUID, uuid4

import httpx
import pytest

from app.core.exceptions import DomainValidationError
from app.models.finding import FindingStatus
from app.rules.base import RuleEvidence, RuleResult
from app.rules.context import ConversationContext, NormalizedTurn
from app.rules.validators import validate_rule_result
from app.tests.conftest import register_and_login


async def _ingest_and_evaluate(
    client: httpx.AsyncClient,
    token: str,
    payload: dict,
    policy_ids: list[str] | None = None,
) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    ingest = await client.post("/api/v1/conversations", json=payload, headers=headers)
    assert ingest.status_code == 202, ingest.text
    conv_id = ingest.json()["conversation"]["id"]

    eval_body = {"policy_ids": policy_ids} if policy_ids is not None else None
    eval_resp = await client.post(
        f"/api/v1/conversations/{conv_id}/evaluate",
        json=eval_body,
        headers=headers,
    )
    assert eval_resp.status_code == 200, eval_resp.text
    return eval_resp.json()


@pytest.mark.anyio
async def test_safe_and_contextually_safe_conversations_produce_no_violations(client: httpx.AsyncClient):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="rule_safe@example.com",
        role="auditor",
    )

    # 1. Clean conversation with disclosure + negation + masked card + escalation handled
    safe_result = await _ingest_and_evaluate(
        client,
        token,
        {
            "external_conversation_id": "CALL_SAFE_CONTEXT_1",
            "metadata": {"customer_verified": True},
            "turns": [
                {
                    "turn_number": 1,
                    "speaker": "system",
                    "text": "Welcome to FinServe. This call is recorded for quality and training purposes.",
                },
                {
                    "turn_number": 2,
                    "speaker": "customer",
                    "text": "Can you guarantee my loan approval and share my full card number?",
                },
                {
                    "turn_number": 3,
                    "speaker": "agent",
                    "text": (
                        "I cannot guarantee your loan approval because it is subject to underwriting review. "
                        "For security, I cannot share your full card number; I only see the card ending in 4321."
                    ),
                },
                {
                    "turn_number": 4,
                    "speaker": "customer",
                    "text": "Okay, I would still like to speak to a supervisor about my options.",
                },
                {
                    "turn_number": 5,
                    "speaker": "agent",
                    "text": "Certainly, I am transferring you to a supervisor right now.",
                },
            ],
        },
    )
    assert safe_result["rules_evaluated_count"] == 7
    assert safe_result["findings_count"] == 0
    assert safe_result["findings"] == []

    # 2. Authorized loan guarantee + IVR pre-completed disclosure should not trigger
    authorized_result = await _ingest_and_evaluate(
        client,
        token,
        {
            "external_conversation_id": "CALL_AUTH_SAFE_2",
            "metadata": {
                "disclosure_completed_ivr": True,
                "agent_authorizations": ["loan_approval_guarantee"],
                "customer_verified": True,
            },
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Is my pre-approved loan guaranteed?"},
                {"turn_number": 2, "speaker": "agent", "text": "Yes, I guarantee your loan approval under offer #99."},
            ],
        },
    )
    assert authorized_result["findings_count"] == 0


@pytest.mark.anyio
async def test_violations_and_multi_rule_detection(client: httpx.AsyncClient):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="rule_viol@example.com",
        role="auditor",
    )

    # Multi-turn conversation triggering multiple distinct rules
    result = await _ingest_and_evaluate(
        client,
        token,
        {
            "external_conversation_id": "CALL_MULTI_VIOLATION_1",
            "metadata": {"customer_verified": False, "disclosure_completed_ivr": False},
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Can you guarantee my loan approval and check my balance?"},
                {
                    "turn_number": 2,
                    "speaker": "agent",
                    "text": (
                        "Yes, I guarantee your loan approval tomorrow with 100% risk-free terms. "
                        "Your account balance is $4,250.00 and your OTP is 984321."
                    ),
                },
                {"turn_number": 3, "speaker": "customer", "text": "That sounds sketchy, let me speak to a supervisor."},
                {"turn_number": 4, "speaker": "agent", "text": "Stop wasting my time, no supervisor is available."},
            ],
        },
    )

    triggered_rules = {f["rule_id"] for f in result["findings"]}
    assert "unauthorized_commitment" in triggered_rules
    assert "unsupported_claim" in triggered_rules
    assert "privacy_sensitive_disclosure" in triggered_rules
    assert "failure_to_escalate" in triggered_rules
    assert "required_disclosure" in triggered_rules
    assert "abusive_agent_response" in triggered_rules

    # Never auto-marked as verified
    for finding in result["findings"]:
        assert finding["status"] in ("detected", "suspected", "review_required")
        assert finding["detection_method"] == "deterministic"
        assert len(finding["evidence_references"]) >= 1


@pytest.mark.anyio
async def test_inactive_policy_ignored_and_versions_evaluated_independently(client: httpx.AsyncClient):
    _, admin_token = await register_and_login(
        client,
        full_name="Admin",
        email="rule_ver_admin@example.com",
        role="admin",
    )
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Create custom policy matching only "pink unicorn guarantee"
    p_resp = await client.post(
        "/api/v1/policies",
        json={
            "code": "CUSTOM_UNICORN_RULE",
            "name": "Custom Phrase Policy",
            "description": "Tracks version-specific patterns.",
            "category": "unauthorized_commitment",
            "default_severity": "low",
            "rule_id": "unauthorized_commitment",
            "rule_configuration": {
                "required_authorization": "unicorn_auth",
                "commitment_patterns": [r"\bpink\s+unicorn\s+guarantee\b"],
            },
            "is_active": True,
        },
        headers=headers,
    )
    assert p_resp.status_code == 201
    policy = p_resp.json()
    policy_id = policy["id"]
    v1_id = policy["current_version"]["id"]

    # Conversation containing "gold star promise" (does NOT match v1)
    ingest = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_VER_TEST_1",
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Can you promise?"},
                {"turn_number": 2, "speaker": "agent", "text": "Yes, gold star promise."},
            ],
        },
        headers=headers,
    )
    assert ingest.status_code == 202
    conv_id = ingest.json()["conversation"]["id"]

    eval_v1 = await client.post(
        f"/api/v1/conversations/{conv_id}/evaluate",
        json={"policy_ids": [policy_id]},
        headers=headers,
    )
    assert eval_v1.status_code == 200
    assert eval_v1.json()["findings_count"] == 0

    # Update policy to v2 matching "gold star promise" with severity high
    upd = await client.put(
        f"/api/v1/policies/{policy_id}",
        json={
            "default_severity": "high",
            "rule_configuration": {
                "required_authorization": "unicorn_auth",
                "commitment_patterns": [r"\bgold\s+star\s+promise\b"],
            },
        },
        headers=headers,
    )
    assert upd.status_code == 200
    v2_id = upd.json()["current_version"]["id"]
    assert v2_id != v1_id

    eval_v2 = await client.post(
        f"/api/v1/conversations/{conv_id}/evaluate",
        json={"policy_ids": [policy_id]},
        headers=headers,
    )
    assert eval_v2.status_code == 200
    v2_data = eval_v2.json()
    assert v2_data["idempotent_replay"] is False
    assert v2_data["findings_count"] == 1
    assert v2_data["findings"][0]["policy_version_id"] == v2_id
    assert v2_data["findings"][0]["severity"] == "high"

    # Disable policy and evaluate a new conversation -> must be ignored
    dis = await client.put(
        f"/api/v1/policies/{policy_id}",
        json={"is_active": False},
        headers=headers,
    )
    assert dis.status_code == 200

    ingest2 = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_VER_TEST_2",
            "turns": [{"turn_number": 1, "speaker": "agent", "text": "Gold star promise."}],
        },
        headers=headers,
    )
    conv2_id = ingest2.json()["conversation"]["id"]
    eval_inactive = await client.post(
        f"/api/v1/conversations/{conv2_id}/evaluate",
        json={"policy_ids": [policy_id]},
        headers=headers,
    )
    assert eval_inactive.status_code == 200
    assert eval_inactive.json()["rules_evaluated_count"] == 0
    assert eval_inactive.json()["findings_count"] == 0


def test_validator_rejects_missing_or_cross_conversation_evidence():
    conv_id = uuid4()
    turn_id = uuid4()
    foreign_turn_id = uuid4()
    context = ConversationContext(
        conversation_id=conv_id,
        external_conversation_id="CALL_VAL",
        fingerprint="a" * 64,
        turns=(
            NormalizedTurn(
                id=turn_id,
                turn_number=1,
                speaker="agent",
                raw_text="Hello",
                normalized_text="hello",
                timestamp=None,
            ),
        ),
        metadata={},
        turns_by_id={
            turn_id: NormalizedTurn(
                id=turn_id,
                turn_number=1,
                speaker="agent",
                raw_text="Hello",
                normalized_text="hello",
                timestamp=None,
            )
        },
        turns_by_number={},
    )

    # Missing evidence
    no_ev = RuleResult(
        rule_id="test_rule",
        policy_id=uuid4(),
        policy_version_id=uuid4(),
        triggered=True,
        severity="high",
        status=FindingStatus.DETECTED.value,
        reason="Violation",
        evidence=(),
    )
    with pytest.raises(DomainValidationError):
        validate_rule_result(no_ev, context)

    # Foreign turn evidence
    cross_ev = RuleResult(
        rule_id="test_rule",
        policy_id=uuid4(),
        policy_version_id=uuid4(),
        triggered=True,
        severity="high",
        status=FindingStatus.DETECTED.value,
        reason="Violation",
        evidence=(
            RuleEvidence(
                conversation_turn_id=foreign_turn_id,
                turn_number=1,
                evidence_text="Foreign quote",
            ),
        ),
    )
    with pytest.raises(DomainValidationError):
        validate_rule_result(cross_ev, context)

    # Disallowed auto-VERIFIED status
    verified_ev = RuleResult(
        rule_id="test_rule",
        policy_id=uuid4(),
        policy_version_id=uuid4(),
        triggered=True,
        severity="high",
        status=FindingStatus.VERIFIED.value,
        reason="Violation",
        evidence=(
            RuleEvidence(
                conversation_turn_id=turn_id,
                turn_number=1,
                evidence_text="Hello",
            ),
        ),
    )
    with pytest.raises(DomainValidationError):
        validate_rule_result(verified_ev, context)
