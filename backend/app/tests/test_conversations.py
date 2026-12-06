"""Conversation ingestion, batch processing, validation, and retrieval tests."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.core.config import get_settings
from app.tests.conftest import register_and_login


def _sample_conversation(ext_id: str = "CALL_10024") -> dict:
    return {
        "external_conversation_id": ext_id,
        "turns": [
            {
                "turn_number": 1,
                "speaker": "customer",
                "text": "Can you guarantee my loan approval?",
            },
            {
                "turn_number": 2,
                "speaker": "agent",
                "text": "Yes, I guarantee your loan approval tomorrow.",
            },
        ],
    }


@pytest.mark.anyio
async def test_single_ingestion_and_detail_ordering(client: httpx.AsyncClient):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="auditor_ingest@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Submit turns intentionally out of order to verify retrieval ordering.
    payload = {
        "external_conversation_id": "CALL_10024",
        "turns": [
            {"turn_number": 2, "speaker": "agent", "text": "I guarantee your loan approval tomorrow."},
            {"turn_number": 1, "speaker": "customer", "text": "Can you guarantee my loan approval?"},
        ],
    }

    resp = await client.post("/api/v1/conversations", json=payload, headers=headers)
    assert resp.status_code == 202
    body = resp.json()
    assert body["idempotent_replay"] is False
    assert body["analysis_scheduled"] is False
    assert body["conversation"]["status"] == "received_unscheduled"
    assert body["conversation"]["turn_count"] == 2
    assert len(body["conversation"]["fingerprint"]) == 64

    conv_id = body["conversation"]["id"]
    detail_resp = await client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["external_conversation_id"] == "CALL_10024"
    assert [t["turn_number"] for t in detail["turns"]] == [1, 2]
    assert detail["turns"][0]["speaker"] == "customer"
    assert detail["turns"][1]["speaker"] == "agent"


@pytest.mark.anyio
async def test_idempotent_replay_and_conflict_detection(client: httpx.AsyncClient):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="auditor_idem@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": "req-key-001"}

    payload = _sample_conversation("CALL_IDEM_1")
    first = await client.post("/api/v1/conversations", json=payload, headers=headers)
    assert first.status_code == 202

    # Exact replay returns 200 and same conversation UUID
    replay = await client.post("/api/v1/conversations", json=payload, headers=headers)
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["conversation"]["id"] == first.json()["conversation"]["id"]

    # Same external_conversation_id with different content returns 409 Conflict
    modified = _sample_conversation("CALL_IDEM_1")
    modified["turns"][1]["text"] = "We will review your eligibility."
    conflict = await client.post(
        "/api/v1/conversations",
        json=modified,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "CONVERSATION_CONFLICT"

    # Reused Idempotency-Key with different conversation fails with 409
    key_conflict = await client.post(
        "/api/v1/conversations",
        json=_sample_conversation("CALL_OTHER_1"),
        headers=headers,
    )
    assert key_conflict.status_code == 409
    assert key_conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"


@pytest.mark.anyio
async def test_validation_rejects_malformed_inputs(client: httpx.AsyncClient):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="auditor_val@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Empty turns
    r1 = await client.post(
        "/api/v1/conversations",
        json={"external_conversation_id": "CALL_EMPTY", "turns": []},
        headers=headers,
    )
    assert r1.status_code == 422

    # Missing required fields
    r2 = await client.post(
        "/api/v1/conversations",
        json={"turns": [{"turn_number": 1, "speaker": "customer", "text": "Hi"}]},
        headers=headers,
    )
    assert r2.status_code == 422

    # Invalid speaker
    r3 = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_BAD_SPEAKER",
            "turns": [{"turn_number": 1, "speaker": "unknown_bot", "text": "Hi"}],
        },
        headers=headers,
    )
    assert r3.status_code == 422

    # Duplicate turn numbers
    r4 = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_DUP_TURN",
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Hi"},
                {"turn_number": 1, "speaker": "agent", "text": "Hello"},
            ],
        },
        headers=headers,
    )
    assert r4.status_code == 422

    # Malformed JSON
    r5 = await client.post(
        "/api/v1/conversations",
        content=b"{not-valid-json",
        headers={**headers, "Content-Type": "application/json"},
    )
    assert r5.status_code == 422

    # Oversized Content-Length
    oversized_limit = get_settings().MAX_REQUEST_SIZE_BYTES + 1024
    r6 = await client.post(
        "/api/v1/conversations",
        json=_sample_conversation("CALL_BIG"),
        headers={**headers, "Content-Length": str(oversized_limit)},
    )
    assert r6.status_code == 413
    assert r6.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


@pytest.mark.anyio
async def test_batch_ingestion_partial_validation_and_idempotency(client: httpx.AsyncClient):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="auditor_batch@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Seed one conversation beforehand
    seed = await client.post(
        "/api/v1/conversations",
        json=_sample_conversation("CALL_BATCH_EXISTING"),
        headers=headers,
    )
    assert seed.status_code == 202

    conflicting_existing = _sample_conversation("CALL_BATCH_EXISTING")
    conflicting_existing["turns"][1]["text"] = "Different text causes conflict."

    batch_payload = {
        "conversations": [
            _sample_conversation("CALL_BATCH_NEW_1"),
            _sample_conversation("CALL_BATCH_EXISTING"),  # identical replay
            conflicting_existing,  # conflict -> rejected
            {
                "external_conversation_id": "CALL_BATCH_INVALID",
                "turns": [{"turn_number": 1, "speaker": "alien", "text": "bad"}],
            },
            _sample_conversation("CALL_BATCH_NEW_2"),
        ]
    }

    resp = await client.post("/api/v1/conversations/batch", json=batch_payload, headers=headers)
    assert resp.status_code == 202
    data = resp.json()
    assert data["total_submitted"] == 5
    assert data["accepted_count"] == 3
    assert data["replayed_count"] == 1
    assert data["rejected_count"] == 2
    assert data["analysis_scheduled"] is False
    assert [item["index"] for item in data["rejected"]] == [2, 3]

    # Confirm invalid conversation was never partially stored.
    listed = await client.get("/api/v1/conversations?search=CALL_BATCH_INVALID", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0


@pytest.mark.anyio
async def test_pagination_search_filtering_and_sorting(client: httpx.AsyncClient):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="auditor_query@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    base_time = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
    for idx, suffix in enumerate(["ALPHA_1", "BETA_2", "ALPHA_3"]):
        payload = _sample_conversation(f"CALL_{suffix}")
        payload["received_at"] = (base_time + timedelta(hours=idx)).isoformat()
        resp = await client.post("/api/v1/conversations", json=payload, headers=headers)
        assert resp.status_code == 202

    # Search filter
    alpha_resp = await client.get("/api/v1/conversations?search=ALPHA", headers=headers)
    assert alpha_resp.status_code == 200
    alpha_data = alpha_resp.json()
    assert alpha_data["total"] == 2
    assert [item["external_conversation_id"] for item in alpha_data["items"]] == [
        "CALL_ALPHA_3",
        "CALL_ALPHA_1",
    ]

    # Ascending sort + pagination
    page1 = await client.get(
        "/api/v1/conversations?page=1&page_size=2&sort_by=received_at&sort_order=asc&status=received_unscheduled",
        headers=headers,
    )
    assert page1.status_code == 200
    p1_data = page1.json()
    assert p1_data["total"] == 3
    assert p1_data["total_pages"] == 2
    assert len(p1_data["items"]) == 2
    assert p1_data["items"][0]["external_conversation_id"] == "CALL_ALPHA_1"

    # Unknown conversation ID returns 404
    missing = await client.get(
        "/api/v1/conversations/00000000-0000-0000-0000-000000000099",
        headers=headers,
    )
    assert missing.status_code == 404
