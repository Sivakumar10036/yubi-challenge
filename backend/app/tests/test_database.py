"""Database constraint, transaction rollback, UTC timestamp, and health tests."""

import uuid
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, ConversationStatus
from app.models.conversation_turn import ConversationTurn
from app.models.role import Role
from app.models.user import User


@pytest.mark.anyio
async def test_health_endpoint_reports_connected_db(client: httpx.AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"


def test_foreign_key_and_unique_constraints(db_session: Session):
    # Foreign key failure on User -> Role
    orphan_user = User(
        full_name="Orphan",
        email="orphan@example.com",
        hashed_password="hash",
        role_id=uuid.uuid4(),
    )
    db_session.add(orphan_user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Foreign key failure on ConversationTurn -> Conversation
    orphan_turn = ConversationTurn(
        conversation_id=uuid.uuid4(),
        turn_number=1,
        speaker="customer",
        text="Orphan turn",
    )
    db_session.add(orphan_turn)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Create valid conversation + turn
    conv = Conversation(
        external_conversation_id="CALL_DB_TEST_1",
        fingerprint="a" * 64,
        status=ConversationStatus.RECEIVED_UNSCHEDULED.value,
        raw_payload={"external_conversation_id": "CALL_DB_TEST_1", "turns": []},
        metadata_json={},
        received_at=datetime.now(timezone.utc),
    )
    conv.turns.append(
        ConversationTurn(
            turn_number=1,
            speaker="customer",
            text="Hello",
            timestamp=datetime.now(timezone.utc),
        )
    )
    db_session.add(conv)
    db_session.commit()

    # Duplicate turn_number within same conversation raises IntegrityError
    dup_turn = ConversationTurn(
        conversation_id=conv.id,
        turn_number=1,
        speaker="agent",
        text="Duplicate turn number",
    )
    db_session.add(dup_turn)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Check constraint blocks invalid speaker at DB level
    bad_speaker_turn = ConversationTurn(
        conversation_id=conv.id,
        turn_number=2,
        speaker="robot",
        text="Invalid speaker",
    )
    db_session.add(bad_speaker_turn)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_transaction_rollback_and_utc_timestamps(db_session: Session):
    role = db_session.scalar(select(Role).where(Role.name == "auditor"))
    assert role is not None

    # Transaction rollback leaves zero persisted rows
    conv = Conversation(
        external_conversation_id="CALL_ROLLBACK_1",
        fingerprint="b" * 64,
        status=ConversationStatus.RECEIVED_UNSCHEDULED.value,
        raw_payload={"test": True},
        metadata_json={},
    )
    db_session.add(conv)
    db_session.flush()
    db_session.rollback()

    assert db_session.scalar(
        select(Conversation).where(Conversation.external_conversation_id == "CALL_ROLLBACK_1")
    ) is None

    # Cascade delete and UTC timezone preservation
    conv2 = Conversation(
        external_conversation_id="CALL_CASCADE_1",
        fingerprint="c" * 64,
        status=ConversationStatus.RECEIVED_UNSCHEDULED.value,
        raw_payload={"test": True},
        metadata_json={},
        received_at=datetime.now(timezone.utc),
    )
    conv2.turns.append(
        ConversationTurn(turn_number=1, speaker="customer", text="Line 1")
    )
    db_session.add(conv2)
    db_session.commit()
    db_session.refresh(conv2)

    assert conv2.received_at.tzinfo == timezone.utc
    assert conv2.created_at.tzinfo == timezone.utc
    conv2_id = conv2.id

    db_session.delete(conv2)
    db_session.commit()

    remaining_turns = db_session.scalars(
        select(ConversationTurn).where(ConversationTurn.conversation_id == conv2_id)
    ).all()
    assert remaining_turns == []
