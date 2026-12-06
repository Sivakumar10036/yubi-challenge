"""Analytics, performance monitoring, and CSV/JSON audit export endpoints."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.authentication import get_current_user, require_roles
from app.models.role import RoleName
from app.models.user import User
from app.schemas.analytics import AnalyticsOverviewResponse, AnalyticsPerformanceResponse
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Get real-time compliance overview metrics and trends",
)
def get_analytics_overview(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    category: str | None = Query(default=None, max_length=64),
    severity: str | None = Query(default=None, max_length=16),
    verification_status: str | None = Query(default=None, max_length=32),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> AnalyticsOverviewResponse:
    return AnalyticsService(db).get_overview(
        date_from=date_from,
        date_to=date_to,
        category=category,
        severity=severity,
        verification_status=verification_status,
    )


@router.get(
    "/performance",
    response_model=AnalyticsPerformanceResponse,
    status_code=status.HTTP_200_OK,
    summary="Get processing latency percentiles, queue depth, failed jobs, and worker status",
)
def get_analytics_performance(
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> AnalyticsPerformanceResponse:
    return AnalyticsService(db).get_performance()


@router.get(
    "/export",
    status_code=status.HTTP_200_OK,
    summary="Export filtered audit findings report as CSV or JSON",
)
def export_analytics_report(
    export_format: Literal["csv", "json"] = Query(default="csv", alias="format"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    category: str | None = Query(default=None, max_length=64),
    severity: str | None = Query(default=None, max_length=16),
    verification_status: str | None = Query(default=None, max_length=32),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(RoleName.ADMIN, RoleName.AUDITOR)),
) -> Response:
    service = AnalyticsService(db)
    items = service.build_export_items(
        date_from=date_from,
        date_to=date_to,
        category=category,
        severity=severity,
        verification_status=verification_status,
    )
    if export_format == "json":
        payload = [item.model_dump(mode="json") for item in items]
        import json

        return Response(
            content=json.dumps({"total": len(payload), "items": payload}, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="voxguard_audit_report.json"'},
        )

    csv_text = service.export_csv(items)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="voxguard_audit_report.csv"'},
    )
