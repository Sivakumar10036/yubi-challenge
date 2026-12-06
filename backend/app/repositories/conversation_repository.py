"""Repository for Conversation and ConversationTurn persistence."""

import math
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session, selectinload

from app.models.conversation import Conversation
from app.models.conversation_turn import ConversationTurn


class ConversationRepository:
    """Parameterized data-access layer for conversations and turns."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, conversation_id: UUID) -> Conversation | None:
        stmt = (
            select(Conversation)
            .options(selectinload(Conversation.turns))
            .where(Conversation.id == conversation_id)
        )
        return self.db.scalar(stmt)

    def get_by_external_id(self, external_conversation_id: str) -> Conversation | None:
        stmt = (
            select(Conversation)
            .options(selectinload(Conversation.turns))
            .where(Conversation.external_conversation_id == external_conversation_id)
        )
        return self.db.scalar(stmt)

    def get_by_idempotency_key(self, idempotency_key: str) -> Conversation | None:
        stmt = (
            select(Conversation)
            .options(selectinload(Conversation.turns))
            .where(Conversation.idempotency_key == idempotency_key)
        )
        return self.db.scalar(stmt)

    def create_conversation_with_turns(
        self,
        *,
        external_conversation_id: str,
        idempotency_key: str | None,
        source_system: str,
        fingerprint: str,
        status: str,
        raw_payload: dict[str, Any],
        metadata_json: dict[str, Any],
        created_by: UUID | None,
        received_at: datetime,
        turns_data: list[dict[str, Any]],
    ) -> Conversation:
        conversation = Conversation(
            external_conversation_id=external_conversation_id,
            idempotency_key=idempotency_key,
            source_system=source_system,
            fingerprint=fingerprint,
            status=status,
            raw_payload=raw_payload,
            metadata_json=metadata_json,
            created_by=created_by,
            received_at=received_at,
        )
        for turn in sorted(turns_data, key=lambda t: t["turn_number"]):
            conversation.turns.append(
                ConversationTurn(
                    turn_number=turn["turn_number"],
                    speaker=turn["speaker"],
                    text=turn["text"],
                    timestamp=turn.get("timestamp"),
                )
            )
        self.db.add(conversation)
        self.db.flush()
        self.db.refresh(conversation)
        return conversation

    def list_conversations(
        self,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
        status: str | None = None,
        sort_by: str = "received_at",
        sort_order: str = "desc",
    ) -> tuple[list[tuple[Conversation, int]], int, int]:
        filters = []
        if search:
            filters.append(Conversation.external_conversation_id.ilike(f"%{search.strip()}%"))
        if status:
            filters.append(Conversation.status == status.strip())

        count_stmt = select(func.count(Conversation.id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        turn_count_subq = (
            select(
                ConversationTurn.conversation_id.label("conv_id"),
                func.count(ConversationTurn.id).label("turn_count"),
            )
            .group_by(ConversationTurn.conversation_id)
            .subquery()
        )

        sort_col = Conversation.created_at if sort_by == "created_at" else Conversation.received_at
        order_expr = asc(sort_col) if sort_order == "asc" else desc(sort_col)

        query = (
            select(
                Conversation,
                func.coalesce(turn_count_subq.c.turn_count, 0).label("turn_count"),
            )
            .outerjoin(turn_count_subq, Conversation.id == turn_count_subq.c.conv_id)
        )
        if filters:
            query = query.where(*filters)
        query = (
            query.order_by(order_expr, Conversation.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )

        rows = self.db.execute(query).all()
        items = [(row[0], int(row[1])) for row in rows]
        return items, total, total_pages
