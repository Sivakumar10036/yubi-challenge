"""Phase 5 tests for Finding lifecycle, Human Review Queue, assignment, RBAC, and concurrency."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.conversation_turn import ConversationTurn
from app.models.finding import Finding
from app.schemas.review import ReviewDecisionRequest, ReviewDecisionType
from app.services.review_service import ReviewService
from app.tests.conftest import register_and_login


async def _create_evaluated_finding(
    client: httpx.AsyncClient,
    token: str,
    ext_id: str,
    text: str = "Yes, I guarantee your loan approval tomorrow.",
) -> tuple[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    ingest = await client.post(
        "/api/v1/conversations",
        json={
            "external_conversation_id": ext_id,
            "metadata": {"disclosure_completed_ivr": True},
            "turns": [
                {"turn_number": 1, "speaker": "customer", "text": "Can you guarantee my loan approval?"},
                {"turn_number": 2, "speaker": "agent", "text": text},
            ],
        },
        headers=headers,
    )
    assert ingest.status_code == 202, ingest.text
    conv_id = ingest.json()["conversation"]["id"]

    eval_resp = await client.post(f"/api/v1/conversations/{conv_id}/evaluate", headers=headers)
    assert eval_resp.status_code == 200, eval_resp.text
    findings = eval_resp.json()["findings"]
    assert len(findings) >= 1
    return conv_id, findings[0]["id"]


@pytest.mark.anyio
async def test_finding_lifecycle_transitions_and_review_history_preserved(
    client: httpx.AsyncClient, db_session: Session
):
    _, admin_token = await register_and_login(
        client, full_name="Admin", email="rev_admin@example.com", role="admin"
    )
    reviewer_user, reviewer_token = await register_and_login(
        client, full_name="Reviewer One", email="rev_one@example.com", role="reviewer"
    )
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    rev_headers = {"Authorization": f"Bearer {reviewer_token}"}

    conv_id, finding_id = await _create_evaluated_finding(client, admin_token, "CALL_REV_LIFE_1")

    # Cannot jump directly from DETECTED to VERIFIED without starting review
    direct_verify = await client.post(
        f"/api/v1/reviews/{finding_id}/decision",
        json={"action": "VERIFY", "comment": "Attempting invalid transition."},
        headers=admin_headers,
    )
    assert direct_verify.status_code == 409
    assert direct_verify.json()["error"]["code"] == "INVALID_STATUS_TRANSITION"

    # Admin assigns to Reviewer One -> REVIEW_REQUIRED
    assign_resp = await client.post(
        f"/api/v1/reviews/{finding_id}/assign",
        json={"reviewer_id": reviewer_user["id"], "comment": "High-priority loan guarantee check."},
        headers=admin_headers,
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["new_status"] == "review_required"
    assert assign_resp.json()["assigned_reviewer_id"] == reviewer_user["id"]

    # Reviewer inspects full evidence context
    ctx_resp = await client.get(f"/api/v1/reviews/{finding_id}", headers=rev_headers)
    assert ctx_resp.status_code == 200
    ctx = ctx_resp.json()
    assert ctx["conversation_id"] == conv_id
    assert ctx["policy"]["policy_code"] == "UNAUTH_LOAN_COMMITMENT"
    assert ctx["policy"]["version_number"] == 1
    assert len(ctx["conversation_turns"]) == 2
    assert ctx["conversation_turns"][1]["is_evidence"] is True
    original_explanation = ctx["automated_explanation"]

    # Reviewer starts review -> UNDER_REVIEW
    start_resp = await client.post(f"/api/v1/reviews/{finding_id}/start", headers=rev_headers)
    assert start_resp.status_code == 200
    assert start_resp.json()["new_status"] == "under_review"
    v_lock = start_resp.json()["version_lock"]

    # Short/empty comment rejected
    bad_comment = await client.post(
        f"/api/v1/reviews/{finding_id}/decision",
        json={"action": "VERIFY", "comment": "ok"},
        headers=rev_headers,
    )
    assert bad_comment.status_code == 422

    # Reviewer verifies finding
    verify_resp = await client.post(
        f"/api/v1/reviews/{finding_id}/decision",
        json={
            "action": "VERIFY",
            "comment": "Confirmed unauthorized loan approval guarantee in turn 2.",
            "expected_version_lock": v_lock,
        },
        headers=rev_headers,
    )
    assert verify_resp.status_code == 200, verify_resp.text
    assert verify_resp.json()["previous_status"] == "under_review"
    assert verify_resp.json()["new_status"] == "verified"

    # Cannot directly mark FALSE_POSITIVE once VERIFIED without reopening
    bad_fp = await client.post(
        f"/api/v1/reviews/{finding_id}/decision",
        json={"action": "MARK_FALSE_POSITIVE", "comment": "Changed mind without reopen."},
        headers=rev_headers,
    )
    assert bad_fp.status_code == 409

    # Reopen requires mandatory reason
    reopen_resp = await client.post(
        f"/api/v1/reviews/{finding_id}/reopen",
        json={"reason": "Additional authorization context received from supervisor."},
        headers=rev_headers,
    )
    assert reopen_resp.status_code == 200
    assert reopen_resp.json()["previous_status"] == "verified"
    assert reopen_resp.json()["new_status"] == "review_required"

    # Start again and mark FALSE_POSITIVE
    start2 = await client.post(f"/api/v1/reviews/{finding_id}/start", headers=rev_headers)
    assert start2.status_code == 200
    fp_resp = await client.post(
        f"/api/v1/reviews/{finding_id}/decision",
        json={"action": "MARK_FALSE_POSITIVE", "comment": "Agent actually held temporary branch waiver."},
        headers=rev_headers,
    )
    assert fp_resp.status_code == 200
    assert fp_resp.json()["new_status"] == "false_positive"

    # Full review history preserved and automated explanation & transcript untouched
    final_ctx = await client.get(f"/api/v1/reviews/{finding_id}", headers=rev_headers)
    assert final_ctx.status_code == 200
    actions = [a["action"] for a in final_ctx.json()["review_actions"]]
    assert actions == ["ASSIGN", "START_REVIEW", "VERIFY", "REOPEN", "START_REVIEW", "MARK_FALSE_POSITIVE"]
    assert final_ctx.json()["automated_explanation"] == original_explanation

    turns_db = db_session.scalars(
        select(ConversationTurn).where(ConversationTurn.conversation_id == UUID(conv_id))
    ).all()
    assert len(turns_db) == 2


@pytest.mark.anyio
async def test_queue_filtering_assignment_release_and_rbac(client: httpx.AsyncClient):
    _, admin_token = await register_and_login(
        client, full_name="Admin", email="rbac_admin@example.com", role="admin"
    )
    _, auditor_token = await register_and_login(
        client, full_name="Auditor", email="rbac_auditor@example.com", role="auditor"
    )
    rev1, rev1_token = await register_and_login(
        client, full_name="Reviewer 1", email="rbac_rev1@example.com", role="reviewer"
    )
    rev2, rev2_token = await register_and_login(
        client, full_name="Reviewer 2", email="rbac_rev2@example.com", role="reviewer"
    )

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    auditor_headers = {"Authorization": f"Bearer {auditor_token}"}
    rev1_headers = {"Authorization": f"Bearer {rev1_token}"}
    rev2_headers = {"Authorization": f"Bearer {rev2_token}"}

    _, f_high = await _create_evaluated_finding(
        client, admin_token, "CALL_Q_1", "Yes, I guarantee your loan approval tomorrow."
    )
    _, f_crit = await _create_evaluated_finding(
        client, admin_token, "CALL_Q_2", "Your SSN is 123-45-6789."
    )

    # Queue sorted by priority puts critical first
    queue = await client.get("/api/v1/reviews?sort_by=priority&sort_order=desc", headers=admin_headers)
    assert queue.status_code == 200
    assert queue.json()["total"] == 2
    assert queue.json()["items"][0]["severity"] == "critical"

    # Filter by severity & category
    filtered = await client.get(
        "/api/v1/reviews?severity=critical&category=privacy_violation", headers=admin_headers
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["finding_id"] == f_crit

    # Reviewer and Auditor cannot assign findings
    for h in (rev1_headers, auditor_headers):
        deny = await client.post(
            f"/api/v1/reviews/{f_crit}/assign",
            json={"reviewer_id": rev1["id"]},
            headers=h,
        )
        assert deny.status_code == 403

    # Admin assigns f_crit to Reviewer 1
    assert (
        await client.post(
            f"/api/v1/reviews/{f_crit}/assign",
            json={"reviewer_id": rev1["id"]},
            headers=admin_headers,
        )
    ).status_code == 200

    # Reviewer 2 cannot see f_crit in queue or inspect/start/release it
    rev2_queue = await client.get("/api/v1/reviews", headers=rev2_headers)
    assert [i["finding_id"] for i in rev2_queue.json()["items"]] == [f_high]

    assert (await client.get(f"/api/v1/reviews/{f_crit}", headers=rev2_headers)).status_code == 403
    assert (await client.post(f"/api/v1/reviews/{f_crit}/start", headers=rev2_headers)).status_code == 403
    assert (await client.post(f"/api/v1/reviews/{f_crit}/release", headers=rev2_headers)).status_code == 403

    # Auditor cannot start or submit decisions
    assert (await client.post(f"/api/v1/reviews/{f_high}/start", headers=auditor_headers)).status_code == 403
    assert (
        await client.post(
            f"/api/v1/reviews/{f_high}/decision",
            json={"action": "DISMISS", "comment": "Auditor should be blocked."},
            headers=auditor_headers,
        )
    ).status_code == 403

    # Reviewer 1 starts and releases back to queue; Admin reassigns to Reviewer 2
    assert (await client.post(f"/api/v1/reviews/{f_crit}/start", headers=rev1_headers)).status_code == 200
    rel = await client.post(
        f"/api/v1/reviews/{f_crit}/release",
        json={"comment": "Escalating to specialist reviewer."},
        headers=rev1_headers,
    )
    assert rel.status_code == 200
    assert rel.json()["new_status"] == "review_required"
    assert rel.json()["assigned_reviewer_id"] is None

    reas = await client.post(
        f"/api/v1/reviews/{f_crit}/assign",
        json={"reviewer_id": rev2["id"]},
        headers=admin_headers,
    )
    assert reas.status_code == 200
    assert reas.json()["action"] == "ASSIGN"
    assert reas.json()["assigned_reviewer_id"] == rev2["id"]


@pytest.mark.anyio
async def test_concurrent_review_decisions_conflict_safely(
    client: httpx.AsyncClient, db_engine: Engine
):
    admin_user, admin_token = await register_and_login(
        client, full_name="Admin", email="conc_admin@example.com", role="admin"
    )
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    _, finding_id = await _create_evaluated_finding(client, admin_token, "CALL_CONC_REV_1")

    start_resp = await client.post(f"/api/v1/reviews/{finding_id}/start", headers=admin_headers)
    assert start_resp.status_code == 200
    lock_val = start_resp.json()["version_lock"]

    SessionFactory = sessionmaker(bind=db_engine, autocommit=False, autoflush=False, expire_on_commit=False)
    admin_uuid = UUID(admin_user["id"])
    finding_uuid = UUID(finding_id)

    def _submit(action: ReviewDecisionType) -> str:
        session = SessionFactory()
        try:
            actor = session.get(type(ReviewService(session).users.get_by_id(admin_uuid)), admin_uuid)
            ReviewService(session).submit_decision(
                finding_uuid,
                ReviewDecisionRequest(
                    action=action,
                    comment=f"Concurrent attempt {action.value}",
                    expected_version_lock=lock_val,
                ),
                current_user=actor,
            )
            return "ok"
        except Exception as exc:
            return type(exc).__name__
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_submit, ReviewDecisionType.VERIFY)
        f2 = pool.submit(_submit, ReviewDecisionType.DISMISS)
        outcomes = [f1.result(), f2.result()]

    assert outcomes.count("ok") == 1, f"outcomes={outcomes}"
    assert outcomes.count("ConflictError") == 1

    # Verify stale expected_version_lock on HTTP API returns 409
    stale = await client.post(
        f"/api/v1/reviews/{finding_id}/reopen",
        json={"reason": "Reopen with stale lock", "expected_version_lock": lock_val},
        headers=admin_headers,
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "CONCURRENT_REVIEW_CONFLICT"
