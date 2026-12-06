"""Phase 5 tests for append-only AuditEvent recording, rollback safety, and hash-chain validation."""

from uuid import UUID

import httpx
import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent
from app.models.finding import EvidenceReference, Finding
from app.models.review_action import ReviewAction
from app.services.audit_service import AuditService
from app.tests.conftest import register_and_login
from app.tests.test_human_review import _create_evaluated_finding


@pytest.mark.anyio
async def test_audit_trail_captures_full_lifecycle_and_hash_chain_validates(
    client: httpx.AsyncClient, db_session: Session
):
    admin_user, admin_token = await register_and_login(
        client, full_name="Audit Admin", email="audit_admin@example.com", role="admin"
    )
    reviewer_user, reviewer_token = await register_and_login(
        client, full_name="Audit Reviewer", email="audit_rev@example.com", role="reviewer"
    )
    _, auditor_token = await register_and_login(
        client, full_name="Audit Auditor", email="audit_aud@example.com", role="auditor"
    )

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    rev_headers = {"Authorization": f"Bearer {reviewer_token}"}
    aud_headers = {"Authorization": f"Bearer {auditor_token}"}

    _, finding_id = await _create_evaluated_finding(client, admin_token, "CALL_AUDIT_1")

    # Assign -> Reassign -> Start -> Verify -> Reopen -> Start -> Dismiss
    assert (
        await client.post(
            f"/api/v1/reviews/{finding_id}/assign",
            json={"reviewer_id": admin_user["id"]},
            headers=admin_headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/reviews/{finding_id}/assign",
            json={"reviewer_id": reviewer_user["id"]},
            headers=admin_headers,
        )
    ).status_code == 200
    assert (await client.post(f"/api/v1/reviews/{finding_id}/start", headers=rev_headers)).status_code == 200
    assert (
        await client.post(
            f"/api/v1/reviews/{finding_id}/decision",
            json={"action": "VERIFY", "comment": "Verified unauthorized guarantee."},
            headers=rev_headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/reviews/{finding_id}/reopen",
            json={"reason": "Re-evaluating with updated supervisor note."},
            headers=rev_headers,
        )
    ).status_code == 200

    # Unauthorized auditor attempt creates REVIEW_ACTION_REJECTED event
    rejected = await client.post(
        f"/api/v1/reviews/{finding_id}/start",
        headers=aud_headers,
    )
    assert rejected.status_code == 403

    # Finding audit history preserves chronological event sequence & before/after state
    history_resp = await client.get(f"/api/v1/audit/findings/{finding_id}", headers=aud_headers)
    assert history_resp.status_code == 200
    events = history_resp.json()
    event_types = [e["event_type"] for e in events]
    assert event_types == [
        "FINDING_CREATED",
        "REVIEWER_ASSIGNED",
        "REVIEWER_REASSIGNED",
        "REVIEW_STARTED",
        "FINDING_VERIFIED",
        "FINDING_REOPENED",
        "REVIEW_ACTION_REJECTED",
    ]
    assert events[4]["previous_state"]["status"] == "under_review"
    assert events[4]["new_state"]["status"] == "verified"
    assert events[4]["actor_id"] == reviewer_user["id"]

    # Reviewer cannot dump global audit stream
    assert (await client.get("/api/v1/audit/events", headers=rev_headers)).status_code == 403
    assert (await client.get("/api/v1/audit/validate", headers=rev_headers)).status_code == 403

    # Global audit events and hash-chain validation succeed
    all_events = await client.get("/api/v1/audit/events?page_size=20", headers=aud_headers)
    assert all_events.status_code == 200
    assert all_events.json()["total"] == 7

    validation = await client.get("/api/v1/audit/validate", headers=aud_headers)
    assert validation.status_code == 200
    val_body = validation.json()
    assert val_body["is_valid"] is True
    assert val_body["total_events_checked"] == 7
    assert val_body["first_sequence"] == 1
    assert val_body["last_sequence"] == 7


@pytest.mark.anyio
async def test_audit_append_only_and_hash_chain_tamper_detection(
    client: httpx.AsyncClient, db_session: Session
):
    _, admin_token = await register_and_login(
        client, full_name="Admin", email="tamper_admin@example.com", role="admin"
    )
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    _, finding_id = await _create_evaluated_finding(client, admin_token, "CALL_TAMPER_1")
    assert (await client.post(f"/api/v1/reviews/{finding_id}/start", headers=admin_headers)).status_code == 200

    ev = db_session.scalar(select(AuditEvent).order_by(AuditEvent.sequence_number.desc()).limit(1))
    assert ev is not None

    # 1. Application ORM before_flush blocks UPDATE and DELETE
    ev.event_type = "TAMPERED"
    with pytest.raises(RuntimeError, match="append-only"):
        db_session.flush()
    db_session.rollback()

    db_session.delete(ev)
    with pytest.raises(RuntimeError, match="append-only"):
        db_session.flush()
    db_session.rollback()

    # 2. Database trigger blocks raw SQL UPDATE and DELETE
    with pytest.raises(DBAPIError):
        db_session.execute(
            update(AuditEvent).where(AuditEvent.id == ev.id).values(event_type="TAMPERED")
        )
    db_session.rollback()

    with pytest.raises(DBAPIError):
        db_session.execute(delete(AuditEvent).where(AuditEvent.id == ev.id))
    db_session.rollback()

    # 3. Simulate DBA-level bypass by dropping SQLite trigger and altering row -> hash chain detects tamper!
    db_session.execute(text("DROP TRIGGER IF EXISTS trg_audit_events_no_update"))
    db_session.execute(
        update(AuditEvent)
        .where(AuditEvent.sequence_number == 1)
        .values(event_type="FORGED_EVENT")
    )
    db_session.commit()

    tamper_check = AuditService(db_session).validate_hash_chain()
    assert tamper_check.is_valid is False
    assert tamper_check.broken_sequence_number == 1


@pytest.mark.anyio
async def test_failed_review_transaction_rolls_back_and_evidence_required_for_verify(
    client: httpx.AsyncClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    _, admin_token = await register_and_login(
        client, full_name="Admin", email="rb_admin@example.com", role="admin"
    )
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    _, finding_id = await _create_evaluated_finding(client, admin_token, "CALL_RB_1")
    finding_uuid = UUID(finding_id)

    assert (await client.post(f"/api/v1/reviews/{finding_id}/start", headers=admin_headers)).status_code == 200

    # Count events & actions before failure
    actions_before = db_session.scalar(select(func.count(ReviewAction.id)))
    events_before = db_session.scalar(select(func.count(AuditEvent.id)))

    # Inject commit failure during VERIFY -> complete rollback, zero partial ReviewAction or AuditEvent
    def _fail_commit():
        raise RuntimeError("Simulated commit failure during review decision")

    monkeypatch.setattr("sqlalchemy.orm.Session.commit", lambda _self: _fail_commit())
    with pytest.raises(RuntimeError, match="Simulated commit failure"):
        await client.post(
            f"/api/v1/reviews/{finding_id}/decision",
            json={"action": "VERIFY", "comment": "Should roll back cleanly."},
            headers=admin_headers,
        )
    monkeypatch.undo()

    db_session.expire_all()
    assert db_session.scalar(select(func.count(ReviewAction.id))) == actions_before
    assert db_session.scalar(select(func.count(AuditEvent.id))) == events_before
    assert db_session.get(Finding, finding_uuid).status == "under_review"

    # Remove evidence references -> VERIFY must be rejected
    db_session.execute(delete(EvidenceReference).where(EvidenceReference.finding_id == finding_uuid))
    db_session.commit()

    no_ev_verify = await client.post(
        f"/api/v1/reviews/{finding_id}/decision",
        json={"action": "VERIFY", "comment": "Cannot verify without evidence."},
        headers=admin_headers,
    )
    assert no_ev_verify.status_code == 422
    assert no_ev_verify.json()["error"]["code"] == "MISSING_EVIDENCE_REFERENCE"
