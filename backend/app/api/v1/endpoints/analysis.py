"""Analysis run query API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.ai.services.semantic_analysis_service import SemanticAnalysisService
from app.db.session import get_db
from app.dependencies.authentication import get_current_user
from app.models.user import User
from app.schemas.analysis import AnalysisRunSummaryResponse

router = APIRouter(prefix="/analysis", tags=["Analysis"])


@router.get(
    "/{analysis_run_id}",
    response_model=AnalysisRunSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get analysis run status, metadata, and deterministic/AI findings",
)
def get_analysis_run(
    analysis_run_id: UUID,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> AnalysisRunSummaryResponse:
    service = SemanticAnalysisService(db)
    return service.get_analysis_run(analysis_run_id)
