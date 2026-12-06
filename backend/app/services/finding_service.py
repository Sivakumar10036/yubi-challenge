"""Finding query service."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.repositories.finding_repository import FindingRepository
from app.schemas.finding import FindingListResponse, FindingRead


class FindingService:
    """Provides paginated and detail access to persisted findings."""

    def __init__(self, db: Session) -> None:
        self.repo = FindingRepository(db)

    def list_findings(
        self,
        *,
        page: int,
        page_size: int,
        conversation_id: UUID | None = None,
        policy_id: UUID | None = None,
        severity: str | None = None,
        status: str | None = None,
        rule_id: str | None = None,
        detection_method: str | None = None,
    ) -> FindingListResponse:
        items, total, total_pages = self.repo.list_findings(
            page=page,
            page_size=page_size,
            conversation_id=conversation_id,
            policy_id=policy_id,
            severity=severity,
            status=status,
            rule_id=rule_id,
            detection_method=detection_method,
        )
        return FindingListResponse(
            items=[FindingRead.from_orm_finding(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_finding(self, finding_id: UUID) -> FindingRead:
        finding = self.repo.get_by_id(finding_id)
        if finding is None:
            raise ResourceNotFoundError(f"Finding '{finding_id}' was not found.", code="FINDING_NOT_FOUND")
        return FindingRead.from_orm_finding(finding)
