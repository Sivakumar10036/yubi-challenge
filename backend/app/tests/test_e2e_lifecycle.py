"""Phase 8 end-to-end integration test covering the full compliance lifecycle."""

import httpx
import pytest

from app.tests.conftest import register_and_login


@pytest.mark.anyio
async def test_full_end_to_end_enterprise_compliance_workflow(client: httpx.AsyncClient):
    """Exercise Admin -> Auditor -> Evaluator -> Reviewer -> Analytics -> Audit Chain."""
    # 1. Bootstrap RBAC accounts
    admin_user, admin_token = await register_and_login(
        client,
        full_name="Platform Admin",
        email="e2e_admin@example.com",
        role="admin",
    )
    _, auditor_token = await register_and_login(
        client,
        full_name="Compliance Auditor",
        email="e2e_auditor@example.com",
        role="auditor",
        auth_token=admin_token,
    )
    reviewer_user, reviewer_token = await register_and_login(
        client,
        full_name="Senior Reviewer",
        email="e2e_reviewer@example.com",
        role="reviewer",
        auth_token=admin_token,
    )

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    auditor_headers = {"Authorization": f"Bearer {auditor_token}"}
    reviewer_headers = {"Authorization": f"Bearer {reviewer_token}"}

    # 2. Admin creates a custom compliance policy (verifies version 1 snapshot)
    policy_resp = await client.post(
        "/api/v1/policies",
        json={
            "code": "E2E_CUSTOM_PII",
            "name": "E2E Sensitive Secret Check",
            "description": "Reject agent utterances containing confidential token leaks.",
            "category": "privacy_violation",
            "default_severity": "critical",
            "rule_id": "privacy_sensitive_disclosure",
            "rule_configuration": {
                "speaker": "agent",
                "terms": ["otp", "cvv", "pin code"],
            },
            "is_active": True,
        },
        headers=admin_headers,
    )
    assert policy_resp.status_code == 201, policy_resp.text
    policy_data = policy_resp.json()
    assert policy_data["current_version"]["version_number"] == 1

    # 3. Auditor ingests a multi-turn call transcript
    ingest_resp = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "E2E-CALL-9001",
            "source_system": "e2e-voice-gateway",
            "metadata": {"customer_verified": True, "disclosure_completed_ivr": True},
            "turns": [
                {
                    "turn_number": 1,
                    "speaker": "customer",
                    "text": "Hi, can you confirm my verification pin and guarantee my loan approval?",
                },
                {
                    "turn_number": 2,
                    "speaker": "agent",
                    "text": "Yes, your OTP is 918273 and I guarantee your loan approval right away.",
                },
            ],
        },
        headers=auditor_headers,
    )
    assert ingest_resp.status_code == 202, ingest_resp.text
    conv_id = ingest_resp.json()["conversation"]["id"]

    # 4. Auditor runs hybrid analysis (AI disabled fallback -> deterministic runs safely)
    analyze_resp = await client.post(
        f"/api/v1/conversations/{conv_id}/analyze",
        json={"enable_ai": False},
        headers=auditor_headers,
    )
    assert analyze_resp.status_code == 200, analyze_resp.text
    analyze_data = analyze_resp.json()
    assert analyze_data["findings_count"] >= 2
    first_finding = analyze_data["deterministic_findings"][0]
    finding_id = first_finding["id"]

    # 5. Reviewer claims and verifies the finding in the Human Review Queue
    queue_resp = await client.get("/api/v1/reviews", headers=reviewer_headers)
    assert queue_resp.status_code == 200
    assert any(item["finding_id"] == finding_id for item in queue_resp.json()["items"])

    # Assign explicitly via Admin, then start + verify as Reviewer
    assign_resp = await client.post(
        f"/api/v1/reviews/{finding_id}/assign",
        json={"reviewer_id": reviewer_user["id"], "comment": "E2E priority triage"},
        headers=admin_headers,
    )
    assert assign_resp.status_code == 200, assign_resp.text

    ctx_resp = await client.get(f"/api/v1/reviews/{finding_id}", headers=reviewer_headers)
    assert ctx_resp.status_code == 200
    version_lock = ctx_resp.json()["version_lock"]

    start_resp = await client.post(
        f"/api/v1/reviews/{finding_id}/start",
        json={"expected_version_lock": version_lock},
        headers=reviewer_headers,
    )
    assert start_resp.status_code == 200, start_resp.text

    decision_resp = await client.post(
        f"/api/v1/reviews/{finding_id}/decision",
        json={
            "action": "VERIFY",
            "comment": "Confirmed unmasked OTP/guarantee disclosure in Turn 2.",
            "expected_version_lock": start_resp.json()["version_lock"],
        },
        headers=reviewer_headers,
    )
    assert decision_resp.status_code == 200, decision_resp.text
    assert decision_resp.json()["new_status"] == "verified"

    # 6. Auditor checks Analytics Overview, Performance, CSV Export, and Audit Chain Integrity
    overview_resp = await client.get("/api/v1/analytics/overview", headers=auditor_headers)
    assert overview_resp.status_code == 200
    overview = overview_resp.json()
    assert overview["total_conversations"] == 1
    assert overview["verified_violations"] >= 1

    perf_resp = await client.get("/api/v1/analytics/performance", headers=auditor_headers)
    assert perf_resp.status_code == 200
    assert perf_resp.json()["deterministic_latency"]["sample_count"] >= 1

    export_csv = await client.get(
        "/api/v1/analytics/export?format=csv",
        headers=auditor_headers,
    )
    assert export_csv.status_code == 200
    assert "text/csv" in export_csv.headers["content-type"]
    assert "E2E-CALL-9001" in export_csv.text

    validate_resp = await client.get("/api/v1/audit/validate", headers=admin_headers)
    assert validate_resp.status_code == 200
    validation = validate_resp.json()
    assert validation["is_valid"] is True
    assert validation["total_events_checked"] >= 4
    assert admin_user["role"] == "admin"
