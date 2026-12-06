"""Conversation ingestion, idempotency, fingerprinting, and retrieval service."""

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.core.metrics import CONVERSATIONS_INGESTED_TOTAL
from app.models.conversation import Conversation, ConversationStatus
from app.repositories.conversation_repository import ConversationRepository
from app.services.job_service import JobService
from app.schemas.conversation import (
    BatchAcceptedItem,
    BatchConversationIngestRequest,
    BatchConversationIngestResponse,
    BatchRejectedItem,
    ConversationCreateRequest,
    ConversationDetailRead,
    ConversationIngestResponse,
    ConversationListResponse,
    ConversationSortField,
    ConversationSummaryRead,
    SortOrder,
)

logger = logging.getLogger("voxguard.conversations")


def compute_conversation_fingerprint(payload: ConversationCreateRequest) -> str:
    """Compute a deterministic SHA-256 fingerprint for canonical conversation content."""
    canonical = {
        "external_conversation_id": payload.external_conversation_id,
        "turns": [
            {
                "turn_number": t.turn_number,
                "speaker": t.speaker.value,
                "text": " ".join(t.text.split()),
            }
            for t in sorted(payload.turns, key=lambda item: item.turn_number)
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class ConversationService:
    """Coordinates conversation validation, idempotent storage, and queries."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = ConversationRepository(db)

    def _check_idempotency(
        self,
        *,
        external_conversation_id: str,
        fingerprint: str,
        idempotency_key: str | None,
    ) -> Conversation | None:
        if idempotency_key:
            existing_by_key = self.repo.get_by_idempotency_key(idempotency_key)
            if existing_by_key is not None:
                if (
                    existing_by_key.external_conversation_id == external_conversation_id
                    and existing_by_key.fingerprint == fingerprint
                ):
                    return existing_by_key
                raise ConflictError(
                    "Idempotency-Key was already used with a different conversation payload.",
                    code="IDEMPOTENCY_KEY_CONFLICT",
                )

        existing_by_ext = self.repo.get_by_external_id(external_conversation_id)
        if existing_by_ext is not None:
            if existing_by_ext.fingerprint == fingerprint:
                return existing_by_ext
            raise ConflictError(
                f"Conversation '{external_conversation_id}' already exists with different content.",
                code="CONVERSATION_CONFLICT",
            )
        return None

    def _persist_single_in_tx(
        self,
        *,
        payload: ConversationCreateRequest,
        raw_payload: dict[str, Any],
        actor_user_id: UUID | None,
        idempotency_key: str | None,
    ) -> tuple[Conversation, bool]:
        fingerprint = compute_conversation_fingerprint(payload)
        existing = self._check_idempotency(
            external_conversation_id=payload.external_conversation_id,
            fingerprint=fingerprint,
            idempotency_key=idempotency_key,
        )
        if existing is not None:
            return existing, True

        settings = get_settings()
        initial_status = (
            ConversationStatus.QUEUED.value
            if settings.ASYNC_INGESTION_DISPATCH
            else ConversationStatus.RECEIVED_UNSCHEDULED.value
        )
        received_at = payload.received_at or datetime.now(timezone.utc)
        turns_data = [
            {
                "turn_number": turn.turn_number,
                "speaker": turn.speaker.value,
                "text": turn.text,
                "timestamp": turn.timestamp,
            }
            for turn in payload.turns
        ]
        conversation = self.repo.create_conversation_with_turns(
            external_conversation_id=payload.external_conversation_id,
            idempotency_key=idempotency_key,
            source_system=payload.source_system,
            fingerprint=fingerprint,
            status=initial_status,
            raw_payload=raw_payload,
            metadata_json=payload.metadata,
            created_by=actor_user_id,
            received_at=received_at,
            turns_data=turns_data,
        )
        return conversation, False

    def ingest_single(
        self,
        *,
        payload: ConversationCreateRequest,
        raw_payload: dict[str, Any],
        actor_user_id: UUID | None,
        idempotency_key: str | None = None,
    ) -> ConversationIngestResponse:
        settings = get_settings()
        cleaned_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
        job_service = JobService(self.db)
        job = None

        try:
            conversation, is_replay = self._persist_single_in_tx(
                payload=payload,
                raw_payload=raw_payload,
                actor_user_id=actor_user_id,
                idempotency_key=cleaned_key,
            )
            if not is_replay:
                if settings.ASYNC_INGESTION_DISPATCH:
                    job = job_service.create_job_record_in_tx(
                        conversation_id=conversation.id,
                        idempotency_key=f"ingest:{conversation.id}:{conversation.fingerprint}",
                        enable_ai=settings.ASYNC_ENABLE_AI_ON_INGEST,
                        triggered_by=actor_user_id,
                    )
                self.db.commit()
            elif settings.ASYNC_INGESTION_DISPATCH:
                job = job_service.repo.get_latest_for_conversation(conversation.id)
        except IntegrityError as exc:
            self.db.rollback()
            # Concurrent race safety: re-check if exact same payload was committed simultaneously.
            fingerprint = compute_conversation_fingerprint(payload)
            existing = self._check_idempotency(
                external_conversation_id=payload.external_conversation_id,
                fingerprint=fingerprint,
                idempotency_key=cleaned_key,
            )
            if existing is None:
                raise ConflictError(
                    "Conversation ingestion conflicted with an existing record.",
                    code="CONVERSATION_CONFLICT",
                ) from exc
            conversation = existing
            is_replay = True
            if settings.ASYNC_INGESTION_DISPATCH:
                job = job_service.repo.get_latest_for_conversation(conversation.id)

        if not is_replay and job is not None:
            job = job_service.dispatch_job(job)
            self.db.refresh(conversation)

        CONVERSATIONS_INGESTED_TOTAL.labels(
            source_system=conversation.source_system,
            idempotent_replay=str(is_replay).lower(),
        ).inc()

        scheduled = bool(job is not None or settings.ASYNC_INGESTION_DISPATCH)
        summary = ConversationSummaryRead.from_orm_conversation(conversation)
        if scheduled:
            msg = (
                "Idempotent replay: existing conversation and background job returned."
                if is_replay
                else "Conversation accepted and queued for background analysis."
            )
        else:
            msg = (
                "Idempotent replay: existing conversation returned; analysis scheduling is not yet enabled."
                if is_replay
                else "Conversation accepted and persisted; analysis scheduling is not yet enabled."
            )
        logger.info(
            "Conversation ingested",
            extra={"conversation_id": str(conversation.id), "user_id": str(actor_user_id)},
        )
        return ConversationIngestResponse(
            conversation=summary,
            idempotent_replay=is_replay,
            analysis_scheduled=scheduled,
            job_id=job.id if job is not None else None,
            message=msg,
        )

    def ingest_batch(
        self,
        *,
        batch_payload: BatchConversationIngestRequest,
        actor_user_id: UUID | None,
    ) -> BatchConversationIngestResponse:
        settings = get_settings()
        job_service = JobService(self.db)
        accepted: list[BatchAcceptedItem] = []
        rejected: list[BatchRejectedItem] = []
        jobs_to_dispatch = []
        replayed_count = 0

        for idx, raw_item in enumerate(batch_payload.conversations):
            raw_ext_id = (
                str(raw_item.get("external_conversation_id"))
                if isinstance(raw_item, dict) and raw_item.get("external_conversation_id") is not None
                else None
            )
            try:
                validated = ConversationCreateRequest.model_validate(raw_item)
            except ValidationError as exc:
                details = [
                    {
                        "loc": list(err.get("loc", [])),
                        "message": err.get("msg", "Invalid value"),
                        "type": err.get("type", "value_error"),
                    }
                    for err in exc.errors()
                ]
                rejected.append(
                    BatchRejectedItem(
                        index=idx,
                        external_conversation_id=raw_ext_id,
                        error_code="VALIDATION_ERROR",
                        message="Conversation failed schema validation.",
                        details=details,
                    )
                )
                continue

            try:
                job = None
                with self.db.begin_nested():
                    conversation, is_replay = self._persist_single_in_tx(
                        payload=validated,
                        raw_payload=raw_item,
                        actor_user_id=actor_user_id,
                        idempotency_key=None,
                    )
                    if not is_replay and settings.ASYNC_INGESTION_DISPATCH:
                        job = job_service.create_job_record_in_tx(
                            conversation_id=conversation.id,
                            idempotency_key=f"ingest:{conversation.id}:{conversation.fingerprint}",
                            enable_ai=settings.ASYNC_ENABLE_AI_ON_INGEST,
                            triggered_by=actor_user_id,
                        )
                        jobs_to_dispatch.append(job)
                if is_replay:
                    replayed_count += 1
                    if settings.ASYNC_INGESTION_DISPATCH:
                        job = job_service.repo.get_latest_for_conversation(conversation.id)
                accepted.append(
                    BatchAcceptedItem(
                        index=idx,
                        external_conversation_id=conversation.external_conversation_id,
                        conversation_id=conversation.id,
                        status=conversation.status,
                        idempotent_replay=is_replay,
                        job_id=job.id if job is not None else None,
                    )
                )
            except ConflictError as exc:
                rejected.append(
                    BatchRejectedItem(
                        index=idx,
                        external_conversation_id=validated.external_conversation_id,
                        error_code=exc.code,
                        message=exc.message,
                        details=exc.details,
                    )
                )
            except IntegrityError:
                rejected.append(
                    BatchRejectedItem(
                        index=idx,
                        external_conversation_id=validated.external_conversation_id,
                        error_code="DATABASE_CONFLICT",
                        message="Database constraint violation while storing conversation.",
                        details=None,
                    )
                )

        self.db.commit()
        for pending_job in jobs_to_dispatch:
            job_service.dispatch_job(pending_job)

        return BatchConversationIngestResponse(
            total_submitted=len(batch_payload.conversations),
            accepted_count=len(accepted),
            replayed_count=replayed_count,
            rejected_count=len(rejected),
            analysis_scheduled=settings.ASYNC_INGESTION_DISPATCH,
            accepted=accepted,
            rejected=rejected,
        )

    def list_conversations(
        self,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
        status: str | None = None,
        sort_by: ConversationSortField = "received_at",
        sort_order: SortOrder = "desc",
    ) -> ConversationListResponse:
        rows, total, total_pages = self.repo.list_conversations(
            page=page,
            page_size=page_size,
            search=search,
            status=status,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        items = [
            ConversationSummaryRead.from_orm_conversation(conv, turn_count=turn_count)
            for conv, turn_count in rows
        ]
        return ConversationListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_conversation(self, conversation_id: UUID) -> ConversationDetailRead:
        conversation = self.repo.get_by_id(conversation_id)
        if conversation is None:
            raise ResourceNotFoundError(
                f"Conversation '{conversation_id}' was not found.",
                code="CONVERSATION_NOT_FOUND",
            )
        return ConversationDetailRead.from_orm_conversation(conversation)
