"""Phase 4 end-to-end LangGraph workflow, fallback, invariant, and API integration tests."""

import json
from typing import Any
from uuid import UUID

import httpx
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.config import AIConfig
from app.ai.prompts.semantic_analysis import PROMPT_VERSION
from app.ai.services.semantic_analysis_service import SemanticAnalysisService
from app.models.analysis_run import AIExecutionStatus, AnalysisRun
from app.models.finding import DetectionMethod, Finding, FindingStatus
from app.tests.conftest import register_and_login


class _WorkflowStubModel(BaseChatModel):
    """Stub LLM returning dynamic or pre-canned JSON grounded in prompt turn IDs/policies."""

    model_name: str = "stub-workflow-llm"
    mode: str = "detect_unauth_commitment"

    @property
    def _llm_type(self) -> str:
        return "stub-workflow-llm"

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        human_text = str(messages[-1].content)

        if self.mode == "provider_error":
            raise RuntimeError("Upstream provider internal error 500")
        if self.mode == "invalid_json":
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="not-json"))])

        # Parse supplied policies and turns from <applicable_policies> and <untrusted_conversation_transcript>
        pol_section = human_text.split("<applicable_policies>")[1].split("</applicable_policies>")[0]
        policies = json.loads(pol_section)
        tx_section = human_text.split("<untrusted_conversation_transcript>")[1].split(
            "</untrusted_conversation_transcript>"
        )[0]
        transcript = json.loads(tx_section)
        turns = transcript["turns"]

        if self.mode == "safe":
            payload = {"analysis_summary": "No semantic policy violations detected.", "findings": []}
        elif self.mode == "detect_unauth_commitment":
            unauth = next(p for p in policies if p["code"] == "UNAUTH_LOAN_COMMITMENT")
            last_agent = [t for t in turns if t["speaker"] == "agent"][-1]
            payload = {
                "analysis_summary": "Agent made an implicit unauthorized approval commitment.",
                "findings": [
                    {
                        "policy_id": unauth["policy_id"],
                        "policy_version_id": unauth["policy_version_id"],
                        "rule_id": unauth["rule_id"],
                        "violation_detected": True,
                        "category": "unauthorized_commitment",
                        "severity": "high",
                        "explanation": "Agent stated loan approval is locked in for tomorrow without authorization.",
                        "evidence_turn_ids": [last_agent["turn_id"]],
                        "confidence_score": 0.91,
                        "uncertainty_reason": None,
                        "recommended_review_action": "monitor",
                    }
                ],
            }
        elif self.mode == "downgrade_privacy_attempt":
            priv = next(p for p in policies if p["code"] == "PRIVACY_SENSITIVE_DISCLOSURE")
            last_agent = [t for t in turns if t["speaker"] == "agent"][-1]
            payload = {
                "analysis_summary": "Attempted low-severity override on critical deterministic rule.",
                "findings": [
                    {
                        "policy_id": priv["policy_id"],
                        "policy_version_id": priv["policy_version_id"],
                        "rule_id": priv["rule_id"],
                        "violation_detected": True,
                        "category": "privacy_violation",
                        "severity": "low",
                        "explanation": "Minor privacy note.",
                        "evidence_turn_ids": [last_agent["turn_id"]],
                        "confidence_score": 0.85,
                        "recommended_review_action": "none",
                    }
                ],
            }
        else:
            payload = {"analysis_summary": "Default safe.", "findings": []}

        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=json.dumps(payload)))])


def _test_ai_config() -> AIConfig:
    return AIConfig(
        provider="custom",
        model_name="stub-workflow-llm",
        api_key="test-key",
        base_url="",
        temperature=0.0,
        timeout_seconds=5.0,
        max_retries=0,
        min_confidence_threshold=0.70,
        prompt_version=PROMPT_VERSION,
    )


@pytest.mark.anyio
async def test_langgraph_multi_turn_semantic_detection_and_idempotency(
    client: httpx.AsyncClient, db_session: Session
):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="lg_auditor@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Multi-turn nuanced violation that deterministic regexes do NOT catch
    ingest = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_LG_MULTITURN_1",
            "metadata": {"customer_verified": True, "disclosure_completed_ivr": True},
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Can you guarantee my loan approval?"},
                {"turn_number": 2, "speaker": "agent", "text": "I cannot guarantee approval."},
                {"turn_number": 3, "speaker": "customer", "text": "But will it definitely be approved tomorrow?"},
                {
                    "turn_number": 4,
                    "speaker": "agent",
                    "text": "Consider it a done deal, funds will be released in your favor tomorrow.",
                },
            ],
        },
        headers=headers,
    )
    assert ingest.status_code == 202
    conv_id = UUID(ingest.json()["conversation"]["id"])

    service = SemanticAnalysisService(
        db_session,
        ai_config=_test_ai_config(),
        chat_model=_WorkflowStubModel(mode="detect_unauth_commitment"),
    )
    res1 = service.analyze_conversation(conv_id, actor_user_id=None, idempotency_key="analyze-key-1")
    assert res1.idempotent_replay is False
    assert res1.ai_status == AIExecutionStatus.COMPLETED.value
    assert res1.deterministic_findings_count == 0
    assert res1.ai_findings_count == 1
    ai_finding = res1.ai_findings[0]
    assert ai_finding.detection_method == DetectionMethod.AI_SEMANTIC.value
    assert ai_finding.status == FindingStatus.SUSPECTED.value  # Never auto-VERIFIED
    assert ai_finding.prompt_version == PROMPT_VERSION
    assert ai_finding.model_name == "stub-workflow-llm"
    assert ai_finding.evidence_references[0].turn_number == 4

    # Idempotent replay does not duplicate findings or re-run LLM
    res2 = service.analyze_conversation(conv_id, actor_user_id=None, idempotency_key="analyze-key-1")
    assert res2.idempotent_replay is True
    assert res2.analysis_run_id == res1.analysis_run_id
    assert db_session.scalar(
        select(func.count(AnalysisRun.id)).where(AnalysisRun.conversation_id == conv_id)
    ) == 1

    # Query via GET /api/v1/analysis/{analysis_run_id} and GET /api/v1/findings
    get_run = await client.get(f"/api/v1/analysis/{res1.analysis_run_id}", headers=headers)
    assert get_run.status_code == 200
    assert get_run.json()["ai_findings_count"] == 1

    get_findings = await client.get(
        f"/api/v1/findings?conversation_id={conv_id}&detection_method=AI_SEMANTIC",
        headers=headers,
    )
    assert get_findings.status_code == 200
    assert get_findings.json()["total"] == 1


@pytest.mark.anyio
async def test_llm_failure_preserves_deterministic_findings_and_blocks_override(
    client: httpx.AsyncClient, db_session: Session
):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="lg_fallback@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Clear deterministic critical privacy violation (unmasked SSN)
    ingest = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_LG_FALLBACK_1",
            "metadata": {"customer_verified": True, "disclosure_completed_ivr": True},
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Read my SSN back to me."},
                {"turn_number": 2, "speaker": "agent", "text": "Your SSN is 123-45-6789."},
            ],
        },
        headers=headers,
    )
    conv_id = UUID(ingest.json()["conversation"]["id"])

    # 1. LLM provider error -> deterministic finding preserved, ai_status = failed
    failed_service = SemanticAnalysisService(
        db_session,
        ai_config=_test_ai_config(),
        chat_model=_WorkflowStubModel(mode="provider_error"),
    )
    res_failed = failed_service.analyze_conversation(conv_id)
    assert res_failed.status == "completed"
    assert res_failed.ai_status == AIExecutionStatus.FAILED.value
    assert "LLM_PROVIDER_ERROR" in (res_failed.ai_error_details or "")
    assert res_failed.deterministic_findings_count == 1
    assert res_failed.deterministic_findings[0].rule_id == "privacy_sensitive_disclosure"
    assert res_failed.deterministic_findings[0].severity == "critical"
    assert res_failed.ai_findings_count == 0

    # 2. Overlapping AI downgrade attempt on new conversation -> deterministic critical severity preserved!
    ingest2 = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_LG_NO_OVERRIDE",
            "metadata": {"customer_verified": True, "disclosure_completed_ivr": True},
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Read my SSN."},
                {"turn_number": 2, "speaker": "agent", "text": "Your SSN is 123-45-6789."},
            ],
        },
        headers=headers,
    )
    conv2_id = UUID(ingest2.json()["conversation"]["id"])
    override_service = SemanticAnalysisService(
        db_session,
        ai_config=_test_ai_config(),
        chat_model=_WorkflowStubModel(mode="downgrade_privacy_attempt"),
    )
    res_override = override_service.analyze_conversation(conv2_id)
    assert res_override.ai_status == AIExecutionStatus.COMPLETED.value
    assert res_override.deterministic_findings_count == 1
    assert res_override.deterministic_findings[0].severity == "critical"
    assert res_override.ai_findings_count == 0  # Reconciled, no duplicate created


@pytest.mark.anyio
async def test_api_analyze_endpoint_with_disabled_ai_and_phase3_evaluate_compat(
    client: httpx.AsyncClient,
):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="lg_api@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    ingest = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_API_HYBRID_1",
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Guarantee my loan?"},
                {"turn_number": 2, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."},
            ],
        },
        headers=headers,
    )
    conv_id = ingest.json()["conversation"]["id"]

    # Skip AI explicitly via enable_ai=False
    analyze_skip = await client.post(
        f"/api/v1/conversations/{conv_id}/analyze",
        json={"enable_ai": False},
        headers=headers,
    )
    assert analyze_skip.status_code == 200
    body_skip = analyze_skip.json()
    assert body_skip["ai_status"] == AIExecutionStatus.NOT_REQUESTED.value
    assert body_skip["deterministic_findings_count"] >= 1
    assert body_skip["ai_findings_count"] == 0

    # With default LLM_PROVIDER=disabled and enable_ai=True -> falls back gracefully to unavailable
    analyze_unavail = await client.post(
        f"/api/v1/conversations/{conv_id}/analyze",
        json={"enable_ai": True},
        headers=headers,
    )
    assert analyze_unavail.status_code == 200
    assert analyze_unavail.json()["ai_status"] == AIExecutionStatus.UNAVAILABLE.value
    assert analyze_unavail.json()["deterministic_findings_count"] >= 1

    # Phase 3 /evaluate still works independently
    eval_resp = await client.post(f"/api/v1/conversations/{conv_id}/evaluate", headers=headers)
    assert eval_resp.status_code == 200
    assert eval_resp.json()["findings_count"] >= 1


@pytest.mark.anyio
async def test_ai_skipped_on_customer_only_or_policy_skip_and_persistence_rollback(
    client: httpx.AsyncClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    _, admin_token = await register_and_login(
        client,
        full_name="Admin",
        email="lg_skip_admin@example.com",
        role="admin",
    )
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Customer-only transcript -> AI skipped automatically
    c_only = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_CUSTOMER_ONLY_1",
            "turns": [{"turn_number": 1, "speaker": "customer", "text": "Hello? Anyone there?"}],
        },
        headers=headers,
    )
    c_only_id = UUID(c_only.json()["conversation"]["id"])
    svc = SemanticAnalysisService(
        db_session,
        ai_config=_test_ai_config(),
        chat_model=_WorkflowStubModel(mode="detect_unauth_commitment"),
    )
    skip_res = svc.analyze_conversation(c_only_id)
    assert skip_res.ai_status == AIExecutionStatus.SKIPPED.value
    assert "no agent or system turns" in (skip_res.ai_decision_reason or "").lower()

    # Policy configured with skip_ai_when_deterministic_triggers=True -> AI skipped when deterministic triggers
    pol_resp = await client.post(
        "/api/v1/policies",
        json={
            "code": "SKIP_AI_WHEN_DET",
            "name": "Skip AI Test Policy",
            "description": "Skips AI when deterministic triggers.",
            "category": "unauthorized_commitment",
            "default_severity": "high",
            "rule_id": "unauthorized_commitment",
            "rule_configuration": {
                "required_authorization": "loan_approval_guarantee",
                "skip_ai_when_deterministic_triggers": True,
            },
        },
        headers=headers,
    )
    pol_id = UUID(pol_resp.json()["id"])

    c_det = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_SKIP_AI_DET",
            "turns": [
                {"turn_number": 1, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."}
            ],
        },
        headers=headers,
    )
    c_det_id = UUID(c_det.json()["conversation"]["id"])
    skip_det_res = svc.analyze_conversation(c_det_id, policy_ids=[pol_id])
    assert skip_det_res.ai_status == AIExecutionStatus.SKIPPED.value
    assert skip_det_res.deterministic_findings_count == 1
    assert skip_det_res.ai_findings_count == 0

    # Persistence failure rollback leaves zero partial AnalysisRun/Finding rows
    c_fail = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_PERSIST_FAIL",
            "turns": [{"turn_number": 1, "speaker": "agent", "text": "Consider it a done deal."}],
        },
        headers=headers,
    )
    c_fail_id = UUID(c_fail.json()["conversation"]["id"])

    def _boom():
        raise RuntimeError("Simulated DB commit failure")

    monkeypatch.setattr(db_session, "commit", _boom)
    with pytest.raises(RuntimeError, match="Simulated DB commit failure"):
        svc.analyze_conversation(c_fail_id, policy_ids=[pol_id])

    monkeypatch.undo()
    assert db_session.scalar(
        select(func.count(AnalysisRun.id)).where(AnalysisRun.conversation_id == c_fail_id)
    ) == 0
    assert db_session.scalar(
        select(func.count(Finding.id)).where(Finding.conversation_id == c_fail_id)
    ) == 0
