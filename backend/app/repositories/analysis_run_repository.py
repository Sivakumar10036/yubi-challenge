"""Repository for AnalysisRun persistence and idempotent lookups."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.analysis_run import AnalysisRun, AnalysisRunStatus
from app.models.finding import Finding


class AnalysisRunRepository:
    """Data-access layer for analysis evaluation runs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_completed_run(self, conversation_id: UUID, run_fingerprint: str) -> AnalysisRun | None:
        stmt = (
            select(AnalysisRun)
            .options(
                selectinload(AnalysisRun.findings).selectinload(Finding.evidence_references),
                selectinload(AnalysisRun.findings).selectinload(Finding.policy),
                selectinload(AnalysisRun.findings).selectinload(Finding.policy_version),
            )
            .where(
                AnalysisRun.conversation_id == conversation_id,
                AnalysisRun.run_fingerprint == run_fingerprint,
                AnalysisRun.status == AnalysisRunStatus.COMPLETED.value,
            )
        )
        return self.db.scalar(stmt)

    def get_by_idempotency_key(self, idempotency_key: str) -> AnalysisRun | None:
        stmt = (
            select(AnalysisRun)
            .options(
                selectinload(AnalysisRun.findings).selectinload(Finding.evidence_references),
                selectinload(AnalysisRun.findings).selectinload(Finding.policy),
                selectinload(AnalysisRun.findings).selectinload(Finding.policy_version),
            )
            .where(AnalysisRun.idempotency_key == idempotency_key)
        )
        return self.db.scalar(stmt)

    def get_by_id_with_findings(self, run_id: UUID) -> AnalysisRun | None:
        stmt = (
            select(AnalysisRun)
            .options(
                selectinload(AnalysisRun.findings).selectinload(Finding.evidence_references),
                selectinload(AnalysisRun.findings).selectinload(Finding.policy),
                selectinload(AnalysisRun.findings).selectinload(Finding.policy_version),
            )
            .where(AnalysisRun.id == run_id)
        )
        return self.db.scalar(stmt)
