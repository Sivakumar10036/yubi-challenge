"""Phase 6 tests for live Analytics, Performance monitoring, CSV/JSON export, and Prometheus /metrics."""

import csv
import io

import httpx
import pytest

from app.tests.conftest import register_and_login


@pytest.mark.anyio
async def test_analytics_overview_performance_export_and_metrics(client: httpx.AsyncClient):
    _, admin_token = await register_and_login(
        client, full_name="Analytics Admin", email="ana_admin@example.com", role="admin"
    )
    _, reviewer_token = await register_and_login(
        client, full_name="Analytics Reviewer", email="ana_rev@example.com", role="reviewer"
    )
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    rev_headers = {"Authorization": f"Bearer {reviewer_token}"}

    # Ingest 2 conversations: 1 violation (verified), 1 safe
    c1 = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_ANA_1",
            "metadata": {"disclosure_completed_ivr": True},
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Guarantee my loan?"},
                {"turn_number": 2, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."},
            ],
        },
        headers=admin_headers,
    )
    c2 = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_ANA_2",
            "metadata": {"disclosure_completed_ivr": True},
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "What are your hours?"},
                {"turn_number": 2, "speaker": "agent", "text": "We are open 9 AM to 5 PM."},
            ],
        },
        headers=admin_headers,
    )
    c1_id = c1.json()["conversation"]["id"]
    c2_id = c2.json()["conversation"]["id"]

    ev1 = await client.post(f"/api/v1/conversations/{c1_id}/evaluate", headers=admin_headers)
    ev2 = await client.post(f"/api/v1/conversations/{c2_id}/evaluate", headers=admin_headers)
    assert ev1.status_code == 200 and ev2.status_code == 200
    finding_id = ev1.json()["findings"][0]["id"]

    # Verify finding via human review workflow
    assert (await client.post(f"/api/v1/reviews/{finding_id}/start", headers=admin_headers)).status_code == 200
    assert (
        await client.post(
            f"/api/v1/reviews/{finding_id}/decision",
            json={"action": "VERIFY", "comment": "Verified for analytics test."},
            headers=admin_headers,
        )
    ).status_code == 200

    # Overview metrics reflect real DB counts
    ov_resp = await client.get("/api/v1/analytics/overview", headers=admin_headers)
    assert ov_resp.status_code == 200
    ov = ov_resp.json()
    assert ov["total_conversations"] == 2
    assert ov["conversations_completed"] == 2
    assert ov["conversations_pending_analysis"] == 0
    assert ov["total_findings"] == 1
    assert ov["verified_violations"] == 1
    assert ov["false_positives"] == 0
    assert ov["violations_by_category"][0]["key"] == "unauthorized_commitment"
    assert ov["violations_by_severity"][0]["key"] == "high"
    assert ov["detection_method_distribution"][0]["key"] == "deterministic"
    assert len(ov["throughput_over_time"]) >= 1

    # Filtered overview (severity=critical -> 0 findings)
    ov_filtered = await client.get("/api/v1/analytics/overview?severity=critical", headers=admin_headers)
    assert ov_filtered.status_code == 200
    assert ov_filtered.json()["total_findings"] == 0

    # Performance metrics reflect real latency samples & worker status
    perf_resp = await client.get("/api/v1/analytics/performance", headers=admin_headers)
    assert perf_resp.status_code == 200
    perf = perf_resp.json()
    assert perf["deterministic_latency"]["sample_count"] == 2
    assert perf["ai_latency"]["sample_count"] == 0
    assert perf["worker_status"]["status"] in ("offline", "unavailable", "online")

    # Export RBAC: Reviewer blocked, Admin allowed for CSV and JSON
    assert (await client.get("/api/v1/analytics/export?format=csv", headers=rev_headers)).status_code == 403

    csv_resp = await client.get(
        "/api/v1/analytics/export?format=csv&verification_status=verified",
        headers=admin_headers,
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == 1
    assert rows[0]["external_conversation_id"] == "CALL_ANA_1"
    assert rows[0]["verification_status"] == "verified"

    json_resp = await client.get("/api/v1/analytics/export?format=json", headers=admin_headers)
    assert json_resp.status_code == 200
    assert json_resp.json()["total"] == 1

    # Prometheus /metrics endpoint
    metrics_resp = await client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "voxguard_http_requests_total" in metrics_resp.text
    assert "voxguard_conversations_ingested_total" in metrics_resp.text
