"""Conversation ingestion and retrieval API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.ai.services.semantic_analysis_service import SemanticAnalysisService
from app.db.session import get_db
from app.dependencies.authentication import get_current_user, require_roles
from app.models.role import RoleName
from app.models.user import User
from app.schemas.analysis import AnalysisRunSummaryResponse, ConversationAnalyzeRequest
from app.schemas.conversation import (
    BatchConversationIngestRequest,
    BatchConversationIngestResponse,
    ConversationCreateRequest,
    ConversationDetailRead,
    ConversationIngestResponse,
    ConversationListResponse,
    ConversationSortField,
    SortOrder,
)
from app.schemas.evaluation import ConversationEvaluateRequest, EvaluationSummaryResponse
from app.services.conversation_service import ConversationService
from app.services.evaluation_service import EvaluationService

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.post(
    "",
    response_model=ConversationIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest a single conversation transcript",
)
async def ingest_conversation(
    request: Request,
    response: Response,
    payload: ConversationCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> ConversationIngestResponse:
    raw_payload = await request.json()
    service = ConversationService(db)
    result = service.ingest_single(
        payload=payload,
        raw_payload=raw_payload,
        actor_user_id=current_user.id,
        idempotency_key=idempotency_key,
    )
    if result.idempotent_replay:
        response.status_code = status.HTTP_200_OK
    return result


@router.post(
    "/batch",
    response_model=BatchConversationIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest a batch of conversation transcripts",
)
def ingest_conversations_batch(
    payload: BatchConversationIngestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> BatchConversationIngestResponse:
    service = ConversationService(db)
    return service.ingest_batch(
        batch_payload=payload,
        actor_user_id=current_user.id,
    )


@router.get(
    "",
    response_model=ConversationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List conversations with pagination, filtering, and sorting",
)
def list_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=128),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    sort_by: ConversationSortField = Query(default="received_at"),
    sort_order: SortOrder = Query(default="desc"),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ConversationListResponse:
    service = ConversationService(db)
    return service.list_conversations(
        page=page,
        page_size=page_size,
        search=search,
        status=status_filter,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailRead,
    status_code=status.HTTP_200_OK,
    summary="Get conversation metadata and ordered turns",
)
def get_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> ConversationDetailRead:
    service = ConversationService(db)
    return service.get_conversation(conversation_id)


@router.post(
    "/{conversation_id}/evaluate",
    response_model=EvaluationSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate a conversation deterministically against active policies",
)
def evaluate_conversation(
    conversation_id: UUID,
    payload: ConversationEvaluateRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> EvaluationSummaryResponse:
    service = EvaluationService(db)
    return service.evaluate_conversation(
        conversation_id,
        policy_ids=payload.policy_ids if payload is not None else None,
        actor_user_id=current_user.id,
    )


@router.post(
    "/{conversation_id}/analyze",
    response_model=AnalysisRunSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Run LangGraph hybrid deterministic + AI semantic analysis",
)
def analyze_conversation(
    conversation_id: UUID,
    payload: ConversationAnalyzeRequest | None = Body(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> AnalysisRunSummaryResponse:
    service = SemanticAnalysisService(db)
    return service.analyze_conversation(
        conversation_id,
        policy_ids=payload.policy_ids if payload is not None else None,
        enable_ai=payload.enable_ai if payload is not None else True,
        actor_user_id=current_user.id,
        idempotency_key=idempotency_key,
    )
