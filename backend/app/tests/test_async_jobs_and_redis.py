"""Phase 6 tests for Redis token revocation, rate limiting, async ingestion, Celery retries, and job recovery."""

from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.redis_client import set_redis_client_override
from app.models.background_job import BackgroundJobRecord, BackgroundJobStatus
from app.models.conversation import Conversation, ConversationStatus
from app.models.finding import Finding
from app.tests.conftest import register_and_login
from app.workers.tasks import execute_analysis_job


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.counters: dict[str, int] = {}

    def ping(self) -> bool:
        return True

    def setex(self, key: str, _ttl: int, value: str) -> bool:
        self.store[key] = value
        return True

    def exists(self, key: str) -> int:
        return 1 if key in self.store else 0

    def incr(self, key: str) -> int:
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    def expire(self, _key: str, _ttl: int) -> bool:
        return True


@pytest.mark.anyio
async def test_redis_logout_revocation_and_rate_limiting(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    fake_redis = _FakeRedis()
    set_redis_client_override(fake_redis)
    try:
        _, token = await register_and_login(
            client, full_name="Redis User", email="redis_user@example.com", role="auditor"
        )
        headers = {"Authorization": f"Bearer {token}"}

        assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200

        # Logout revokes JTI in Redis
        assert (await client.post("/api/v1/auth/logout", headers=headers)).status_code == 200
        revoked = await client.get("/api/v1/auth/me", headers=headers)
        assert revoked.status_code == 401
        assert revoked.json()["error"]["code"] == "TOKEN_REVOKED"

        # Health endpoint reports redis connected
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["redis"] == "connected"

        # Rate limit test
        monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")
        get_settings.cache_clear()
        client2_resp1 = await client.get("/api/v1/policies")
        client2_resp2 = await client.get("/api/v1/policies")
        client2_resp3 = await client.get("/api/v1/policies")
        assert client2_resp1.status_code == 401
        assert client2_resp2.status_code == 401
        assert client2_resp3.status_code == 429
        assert client2_resp3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        set_redis_client_override(None)
        monkeypatch.delenv("RATE_LIMIT_PER_MINUTE", raising=False)
        get_settings.cache_clear()


@pytest.mark.anyio
async def test_async_ingestion_dispatch_idempotency_and_broker_failure_visibility(
    client: httpx.AsyncClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    _, auditor_token = await register_and_login(
        client, full_name="Async Auditor", email="async_aud@example.com", role="auditor"
    )
    _, reviewer_token = await register_and_login(
        client, full_name="Async Reviewer", email="async_rev@example.com", role="reviewer"
    )
    aud_headers = {"Authorization": f"Bearer {auditor_token}"}
    rev_headers = {"Authorization": f"Bearer {reviewer_token}"}

    dispatched_job_ids: list[str] = []
    monkeypatch.setenv("ASYNC_INGESTION_DISPATCH", "true")
    monkeypatch.setenv("ASYNC_ENABLE_AI_ON_INGEST", "false")
    get_settings.cache_clear()

    def _fake_delay(job_id: str):
        dispatched_job_ids.append(job_id)
        return SimpleNamespace(id=f"celery-task-{len(dispatched_job_ids)}")

    monkeypatch.setattr("app.services.job_service.analyze_conversation_task.delay", _fake_delay)

    payload = {
        "external_conversation_id": "CALL_ASYNC_1",
        "turns": [
            {"turn_number": 1, "speaker": "customer", "text": "Can you guarantee my loan approval?"},
            {"turn_number": 2, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."},
        ],
    }
    ingest1 = await client.post("/api/v1/conversations", json=payload, headers=aud_headers)
    assert ingest1.status_code == 202
    body1 = ingest1.json()
    assert body1["analysis_scheduled"] is True
    assert body1["conversation"]["status"] == "queued"
    assert body1["job_id"] is not None
    assert len(dispatched_job_ids) == 1

    # Idempotent replay does NOT enqueue a duplicate job
    ingest_replay = await client.post("/api/v1/conversations", json=payload, headers=aud_headers)
    assert ingest_replay.status_code == 200
    assert ingest_replay.json()["idempotent_replay"] is True
    assert ingest_replay.json()["job_id"] == body1["job_id"]
    assert len(dispatched_job_ids) == 1

    # Reviewer blocked from /api/v1/jobs
    assert (await client.get("/api/v1/jobs", headers=rev_headers)).status_code == 403

    # Broker failure makes job visible as FAILED instead of losing it
    def _broker_down(_job_id: str):
        raise ConnectionError("Redis broker unreachable")

    monkeypatch.setattr("app.services.job_service.analyze_conversation_task.delay", _broker_down)
    ingest_fail = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_ASYNC_BROKER_DOWN",
            "turns": [{"turn_number": 1, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."}],
        },
        headers=aud_headers,
    )
    assert ingest_fail.status_code == 202
    failed_job_id = ingest_fail.json()["job_id"]

    job_detail = await client.get(f"/api/v1/jobs/{failed_job_id}", headers=aud_headers)
    assert job_detail.status_code == 200
    assert job_detail.json()["status"] == "failed"
    assert "BrokerDispatchError" in (job_detail.json()["last_error"] or "")

    # Recover job via POST /api/v1/jobs/{id}/retry once broker is back
    monkeypatch.setattr("app.services.job_service.analyze_conversation_task.delay", _fake_delay)
    retry_resp = await client.post(f"/api/v1/jobs/{failed_job_id}/retry", headers=aud_headers)
    assert retry_resp.status_code == 200
    assert retry_resp.json()["job"]["status"] == "queued"

    get_settings.cache_clear()


@pytest.mark.anyio
async def test_worker_execution_duplicate_delivery_backoff_dead_letter_and_recovery(
    client: httpx.AsyncClient, db_engine: Engine, monkeypatch: pytest.MonkeyPatch
):
    _, token = await register_and_login(
        client, full_name="Worker Auditor", email="worker_aud@example.com", role="auditor"
    )
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setenv("ASYNC_INGESTION_DISPATCH", "true")
    monkeypatch.setenv("ASYNC_ENABLE_AI_ON_INGEST", "false")
    monkeypatch.setenv("CELERY_MAX_RETRIES", "2")
    get_settings.cache_clear()
    monkeypatch.setattr(
        "app.services.job_service.analyze_conversation_task.delay",
        lambda jid: SimpleNamespace(id=f"task-{jid}"),
    )

    ingest = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_WORKER_EXEC_1",
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Guarantee my loan?"},
                {"turn_number": 2, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."},
            ],
        },
        headers=headers,
    )
    job_id = UUID(ingest.json()["job_id"])
    conv_id = UUID(ingest.json()["conversation"]["id"])

    SessionFactory = sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)

    # 1. Simulate transient error -> RETRYING with backoff, then 2nd failure -> DEAD_LETTER
    class _BoomService:
        def __init__(self, *_args, **_kwargs):
            pass

        def analyze_conversation(self, *_args, **_kwargs):
            raise RuntimeError("Transient DB/worker failure")

    res_attempt1 = execute_analysis_job(
        job_id, session_factory=SessionFactory, analysis_service_cls=_BoomService
    )
    assert res_attempt1["status"] == BackgroundJobStatus.RETRYING.value
    assert res_attempt1["retry_in_seconds"] == 2

    res_attempt2 = execute_analysis_job(
        job_id, session_factory=SessionFactory, analysis_service_cls=_BoomService
    )
    assert res_attempt2["status"] == BackgroundJobStatus.DEAD_LETTER.value

    verify_session = SessionFactory()
    try:
        conv_row = verify_session.get(Conversation, conv_id)
        assert conv_row is not None and conv_row.status == ConversationStatus.FAILED.value
    finally:
        verify_session.close()

    # 2. Recover dead-letter job via API retry, then execute worker successfully
    retry_resp = await client.post(f"/api/v1/jobs/{job_id}/retry", headers=headers)
    assert retry_resp.status_code == 200

    ok_outcome = execute_analysis_job(job_id, session_factory=SessionFactory)
    assert ok_outcome["status"] == BackgroundJobStatus.COMPLETED.value
    assert ok_outcome["findings_count"] >= 1

    # 3. Duplicate job delivery does not re-execute or duplicate findings
    dup_outcome = execute_analysis_job(job_id, session_factory=SessionFactory)
    assert dup_outcome["status"] == "already_completed"

    verify_session2 = SessionFactory()
    try:
        finding_count = verify_session2.scalar(
            select(func.count(Finding.id)).where(Finding.conversation_id == conv_id)
        )
        assert finding_count == ok_outcome["findings_count"]
    finally:
        verify_session2.close()
        get_settings.cache_clear()
