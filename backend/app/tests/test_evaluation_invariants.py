"""Phase 3 system invariants, idempotency, concurrency, rollback, and findings API tests."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models.analysis_run import AnalysisRun
from app.models.conversation import Conversation
from app.models.finding import EvidenceReference, Finding
from app.rules.engine import DeterministicRuleEngine
from app.services.evaluation_service import EvaluationService
from app.tests.conftest import register_and_login


@pytest.mark.anyio
async def test_policy_version_preserved_and_transcript_unchanged_after_evaluation(
    client: httpx.AsyncClient, db_session: Session
):
    _, admin_token = await register_and_login(
        client,
        full_name="Admin",
        email="inv_admin@example.com",
        role="admin",
    )
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Find seeded UNAUTH_LOAN_COMMITMENT policy
    policies_resp = await client.get("/api/v1/policies?search=UNAUTH_LOAN_COMMITMENT", headers=headers)
    assert policies_resp.status_code == 200
    unauth_policy = policies_resp.json()["items"][0]
    policy_id = unauth_policy["id"]
    v1_id = unauth_policy["current_version"]["id"]

    raw_turns = [
        {"turn_number": 1, "speaker": "customer", "text": "Can you guarantee my loan approval?"},
        {"turn_number": 2, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."},
    ]
    ingest = await client.post(
        "/api/v1/conversations",
        json={"external_conversation_id": "CALL_INV_1", "turns": raw_turns},
        headers=headers,
    )
    assert ingest.status_code == 202
    conv_id = ingest.json()["conversation"]["id"]

    # Evaluate against v1
    eval1 = await client.post(
        f"/api/v1/conversations/{conv_id}/evaluate",
        json={"policy_ids": [policy_id]},
        headers=headers,
    )
    assert eval1.status_code == 200
    data1 = eval1.json()
    assert data1["idempotent_replay"] is False
    assert data1["findings_count"] == 1
    finding_id = data1["findings"][0]["id"]
    assert data1["findings"][0]["policy_version_id"] == v1_id
    assert data1["findings"][0]["policy_version_number"] == 1

    # Update policy to v2
    upd = await client.put(
        f"/api/v1/policies/{policy_id}",
        json={"default_severity": "critical"},
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["current_version"]["version_number"] == 2

    # Original finding STILL references v1
    finding_resp = await client.get(f"/api/v1/findings/{finding_id}", headers=headers)
    assert finding_resp.status_code == 200
    assert finding_resp.json()["policy_version_id"] == v1_id
    assert finding_resp.json()["policy_version_number"] == 1

    # Transcript and raw_payload remain unchanged
    conv_db = db_session.scalar(select(Conversation).where(Conversation.id == UUID(conv_id)))
    assert conv_db is not None
    assert conv_db.raw_payload["turns"] == raw_turns
    assert [t.text for t in sorted(conv_db.turns, key=lambda x: x.turn_number)] == [
        "Can you guarantee my loan approval?",
        "Yes, I guarantee your loan approval tomorrow.",
    ]


@pytest.mark.anyio
async def test_repeated_evaluation_is_idempotent_and_findings_filterable(
    client: httpx.AsyncClient, db_session: Session
):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="inv_idem@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    ingest = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_INV_IDEM",
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Guarantee my loan?"},
                {"turn_number": 2, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."},
            ],
        },
        headers=headers,
    )
    conv_id = ingest.json()["conversation"]["id"]

    first = await client.post(f"/api/v1/conversations/{conv_id}/evaluate", headers=headers)
    assert first.status_code == 200
    assert first.json()["idempotent_replay"] is False

    second = await client.post(f"/api/v1/conversations/{conv_id}/evaluate", headers=headers)
    assert second.status_code == 200
    assert second.json()["idempotent_replay"] is True
    assert second.json()["analysis_run_id"] == first.json()["analysis_run_id"]
    assert second.json()["findings_count"] == first.json()["findings_count"]

    run_count = db_session.scalar(
        select(func.count(AnalysisRun.id)).where(AnalysisRun.conversation_id == UUID(conv_id))
    )
    assert run_count == 1

    # Findings list & detail APIs
    findings_list = await client.get(
        f"/api/v1/findings?conversation_id={conv_id}&severity=high",
        headers=headers,
    )
    assert findings_list.status_code == 200
    assert findings_list.json()["total"] >= 1


@pytest.mark.anyio
async def test_concurrent_evaluations_do_not_duplicate_findings(
    client: httpx.AsyncClient, db_engine: Engine
):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="inv_conc@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    ingest = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_INV_CONCURRENT",
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Guarantee my loan?"},
                {"turn_number": 2, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."},
            ],
        },
        headers=headers,
    )
    conv_uuid = UUID(ingest.json()["conversation"]["id"])
    SessionFactory = sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)

    def _run_eval() -> tuple[UUID, int]:
        session = SessionFactory()
        try:
            res = EvaluationService(session).evaluate_conversation(conv_uuid)
            return res.analysis_run_id, res.findings_count
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(_run_eval) for _ in range(5)]
        outcomes = [f.result() for f in futures]

    run_ids = {item[0] for item in outcomes}
    assert len(run_ids) == 1

    verify_session = SessionFactory()
    try:
        total_runs = verify_session.scalar(
            select(func.count(AnalysisRun.id)).where(AnalysisRun.conversation_id == conv_uuid)
        )
        assert total_runs == 1
    finally:
        verify_session.close()


@pytest.mark.anyio
async def test_cross_conversation_evidence_blocked_and_failure_rolls_back(
    client: httpx.AsyncClient, db_session: Session
):
    _, token = await register_and_login(
        client,
        full_name="Auditor",
        email="inv_fk@example.com",
        role="auditor",
    )
    headers = {"Authorization": f"Bearer {token}"}

    c1 = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_FK_1",
            "turns": [
                {"turn_number": 1, "speaker": "agent", "text": "Yes, I guarantee your loan approval tomorrow."},
            ],
        },
        headers=headers,
    )
    c2 = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": "CALL_FK_2",
            "turns": [{"turn_number": 1, "speaker": "customer", "text": "Other conversation turn"}],
        },
        headers=headers,
    )
    c1_id = UUID(c1.json()["conversation"]["id"])
    c2_id = UUID(c2.json()["conversation"]["id"])

    # Evaluate c1 normally
    ev1 = await client.post(f"/api/v1/conversations/{c1_id}/evaluate", headers=headers)
    assert ev1.status_code == 200
    finding_id = UUID(ev1.json()["findings"][0]["id"])

    c2_detail = await client.get(f"/api/v1/conversations/{c2_id}", headers=headers)
    c2_turn_id = UUID(c2_detail.json()["turns"][0]["id"])

    # Attempting to attach c2's turn as evidence for c1's finding must fail composite FK constraint!
    bad_ev = EvidenceReference(
        finding_id=finding_id,
        conversation_id=c1_id,
        conversation_turn_id=c2_turn_id,
        turn_number=1,
        evidence_text="Cross-conversation leak attempt",
        evidence_type="turn_quote",
    )
    db_session.add(bad_ev)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Injected failure mid-evaluation must leave zero partial analysis_runs or findings on c2
    class FailingEngine(DeterministicRuleEngine):
        def evaluate(self, context, policy_specs):
            raise RuntimeError("Simulated mid-evaluation failure")

    with pytest.raises(RuntimeError, match="Simulated mid-evaluation failure"):
        EvaluationService(db_session, engine=FailingEngine()).evaluate_conversation(c2_id)

    assert db_session.scalar(
        select(func.count(AnalysisRun.id)).where(AnalysisRun.conversation_id == c2_id)
    ) == 0
    assert db_session.scalar(
        select(func.count(Finding.id)).where(Finding.conversation_id == c2_id)
    ) == 0
