"""Live PostgreSQL analytics, latency percentiles, worker status, and report exports."""

import csv
from datetime import datetime, timezone
import io
import json
import math
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.config import get_settings
from app.models.analysis_run import AIExecutionStatus, AnalysisRun, AnalysisRunStatus
from app.models.background_job import BackgroundJobRecord, BackgroundJobStatus
from app.models.conversation import Conversation, ConversationStatus
from app.models.finding import Finding, FindingStatus
from app.models.policy_version import PolicyVersion
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    AnalyticsPerformanceResponse,
    CountBreakdownItem,
    ExportReportItem,
    LatencyPercentilesRead,
    ThroughputBucketItem,
    WorkerStatusRead,
)
from app.workers.celery_app import celery_app


def _percentile(sorted_values: list[int], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    idx = (len(sorted_values) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return float(sorted_values[lo])
    frac = idx - lo
    return round(sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac, 2)


def _summarize_latencies(values: list[int]) -> LatencyPercentilesRead:
    if not values:
        return LatencyPercentilesRead(p50_ms=0.0, p95_ms=0.0, p99_ms=0.0, avg_ms=0.0, sample_count=0)
    ordered = sorted(values)
    avg = round(sum(ordered) / len(ordered), 2)
    return LatencyPercentilesRead(
        p50_ms=_percentile(ordered, 50.0),
        p95_ms=_percentile(ordered, 95.0),
        p99_ms=_percentile(ordered, 99.0),
        avg_ms=avg,
        sample_count=len(ordered),
    )


def _normalize_dt(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class AnalyticsService:
    """Computes strictly real database-backed analytics and audit exports."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _finding_filters(
        self,
        *,
        date_from: datetime | None,
        date_to: datetime | None,
        category: str | None,
        severity: str | None,
        verification_status: str | None,
    ) -> list:
        filters = []
        if date_from is not None:
            filters.append(Finding.created_at >= _normalize_dt(date_from))
        if date_to is not None:
            filters.append(Finding.created_at <= _normalize_dt(date_to))
        if category:
            filters.append(PolicyVersion.category == category.strip().lower())
        if severity:
            filters.append(Finding.severity == severity.strip().lower())
        if verification_status:
            filters.append(Finding.status == verification_status.strip().lower())
        return filters

    def get_overview(
        self,
        *,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        category: str | None = None,
        severity: str | None = None,
        verification_status: str | None = None,
    ) -> AnalyticsOverviewResponse:
        conv_filters = []
        if date_from is not None:
            conv_filters.append(Conversation.received_at >= _normalize_dt(date_from))
        if date_to is not None:
            conv_filters.append(Conversation.received_at <= _normalize_dt(date_to))

        conv_rows = self.db.execute(
            select(Conversation.status, Conversation.received_at).where(*conv_filters)
        ).all()
        total_conversations = len(conv_rows)
        pending_statuses = {
            ConversationStatus.RECEIVED_UNSCHEDULED.value,
            ConversationStatus.QUEUED.value,
            ConversationStatus.PROCESSING.value,
        }
        completed_statuses = {
            ConversationStatus.EVALUATED_DETERMINISTIC.value,
            ConversationStatus.ANALYZED_HYBRID.value,
            ConversationStatus.ANALYZED_PARTIAL.value,
            ConversationStatus.COMPLETED.value,
        }
        conversations_pending = sum(1 for st, _ in conv_rows if st in pending_statuses)
        conversations_completed = sum(1 for st, _ in conv_rows if st in completed_statuses)
        conversations_failed = sum(1 for st, _ in conv_rows if st == ConversationStatus.FAILED.value)

        f_filters = self._finding_filters(
            date_from=date_from,
            date_to=date_to,
            category=category,
            severity=severity,
            verification_status=verification_status,
        )
        finding_rows = self.db.execute(
            select(
                Finding.status,
                Finding.severity,
                Finding.detection_method,
                PolicyVersion.category,
                Finding.created_at,
            )
            .join(PolicyVersion, Finding.policy_version_id == PolicyVersion.id)
            .where(*f_filters)
        ).all()

        total_findings = len(finding_rows)
        verified_violations = sum(1 for r in finding_rows if r[0] == FindingStatus.VERIFIED.value)
        false_positives = sum(1 for r in finding_rows if r[0] == FindingStatus.FALSE_POSITIVE.value)
        dismissed_findings = sum(1 for r in finding_rows if r[0] == FindingStatus.DISMISSED.value)
        pending_review_findings = sum(
            1
            for r in finding_rows
            if r[0]
            in (
                FindingStatus.DETECTED.value,
                FindingStatus.SUSPECTED.value,
                FindingStatus.REVIEW_REQUIRED.value,
                FindingStatus.UNDER_REVIEW.value,
            )
        )

        cat_counts: dict[str, int] = {}
        sev_counts: dict[str, int] = {}
        method_counts: dict[str, int] = {}
        daily_conv: dict[str, int] = {}
        daily_find: dict[str, int] = {}

        for _, rec_at in conv_rows:
            day_key = _normalize_dt(rec_at).strftime("%Y-%m-%d")
            daily_conv[day_key] = daily_conv.get(day_key, 0) + 1

        for _, sev, method, cat, created_at in finding_rows:
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
            sev_counts[sev] = sev_counts.get(sev, 0) + 1
            method_counts[method] = method_counts.get(method, 0) + 1
            day_key = _normalize_dt(created_at).strftime("%Y-%m-%d")
            daily_find[day_key] = daily_find.get(day_key, 0) + 1

        all_days = sorted(set(daily_conv.keys()) | set(daily_find.keys()))
        throughput = [
            ThroughputBucketItem(
                date=day,
                conversations_count=daily_conv.get(day, 0),
                findings_count=daily_find.get(day, 0),
            )
            for day in all_days
        ]

        return AnalyticsOverviewResponse(
            total_conversations=total_conversations,
            conversations_pending_analysis=conversations_pending,
            conversations_completed=conversations_completed,
            conversations_failed=conversations_failed,
            total_findings=total_findings,
            verified_violations=verified_violations,
            false_positives=false_positives,
            dismissed_findings=dismissed_findings,
            pending_review_findings=pending_review_findings,
            violations_by_category=[
                CountBreakdownItem(key=k, count=v)
                for k, v in sorted(cat_counts.items(), key=lambda x: (-x[1], x[0]))
            ],
            violations_by_severity=[
                CountBreakdownItem(key=k, count=v)
                for k, v in sorted(sev_counts.items(), key=lambda x: (-x[1], x[0]))
            ],
            detection_method_distribution=[
                CountBreakdownItem(key=k, count=v)
                for k, v in sorted(method_counts.items(), key=lambda x: (-x[1], x[0]))
            ],
            throughput_over_time=throughput,
        )

    def _inspect_worker_status(self) -> WorkerStatusRead:
        settings = get_settings()
        if not settings.REDIS_URL and settings.CELERY_TASK_ALWAYS_EAGER:
            return WorkerStatusRead(
                status="online",
                active_workers=1,
                concurrency_configured=settings.CELERY_WORKER_CONCURRENCY,
            )
        if not settings.REDIS_URL:
            return WorkerStatusRead(
                status="unavailable",
                active_workers=0,
                concurrency_configured=settings.CELERY_WORKER_CONCURRENCY,
            )
        try:
            replies = celery_app.control.inspect(timeout=0.4).ping() or {}
            active_count = len(replies)
            return WorkerStatusRead(
                status="online" if active_count > 0 else "offline",
                active_workers=active_count,
                concurrency_configured=settings.CELERY_WORKER_CONCURRENCY,
            )
        except Exception:
            return WorkerStatusRead(
                status="offline",
                active_workers=0,
                concurrency_configured=settings.CELERY_WORKER_CONCURRENCY,
            )

    def get_performance(self) -> AnalyticsPerformanceResponse:
        runs = self.db.execute(
            select(
                AnalysisRun.deterministic_latency_ms,
                AnalysisRun.ai_latency_ms,
                AnalysisRun.ai_status,
            ).where(AnalysisRun.status == AnalysisRunStatus.COMPLETED.value)
        ).all()

        det_latencies = [int(r[0]) for r in runs if r[0] is not None]
        ai_latencies = [
            int(r[1])
            for r in runs
            if r[1] is not None and r[2] == AIExecutionStatus.COMPLETED.value
        ]

        job_statuses = list(self.db.scalars(select(BackgroundJobRecord.status)).all())
        queue_backlog = sum(
            1
            for st in job_statuses
            if st in (BackgroundJobStatus.QUEUED.value, BackgroundJobStatus.RETRYING.value)
        )
        running_jobs = sum(1 for st in job_statuses if st == BackgroundJobStatus.RUNNING.value)
        failed_jobs = sum(
            1
            for st in job_statuses
            if st in (BackgroundJobStatus.FAILED.value, BackgroundJobStatus.DEAD_LETTER.value)
        )
        completed_jobs = sum(1 for st in job_statuses if st == BackgroundJobStatus.COMPLETED.value)
        total_jobs = len(job_statuses)
        failure_rate = round(failed_jobs / total_jobs, 4) if total_jobs > 0 else 0.0

        return AnalyticsPerformanceResponse(
            deterministic_latency=_summarize_latencies(det_latencies),
            ai_latency=_summarize_latencies(ai_latencies),
            queue_backlog=queue_backlog,
            running_jobs=running_jobs,
            failed_jobs=failed_jobs,
            completed_jobs=completed_jobs,
            total_jobs=total_jobs,
            failure_rate=failure_rate,
            worker_status=self._inspect_worker_status(),
        )

    def build_export_items(
        self,
        *,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        category: str | None = None,
        severity: str | None = None,
        verification_status: str | None = None,
    ) -> list[ExportReportItem]:
        f_filters = self._finding_filters(
            date_from=date_from,
            date_to=date_to,
            category=category,
            severity=severity,
            verification_status=verification_status,
        )
        rows = self.db.execute(
            select(Finding, Conversation.external_conversation_id)
            .join(Conversation, Finding.conversation_id == Conversation.id)
            .join(PolicyVersion, Finding.policy_version_id == PolicyVersion.id)
            .options(
                selectinload(Finding.evidence_references),
                joinedload(Finding.policy),
                joinedload(Finding.policy_version),
            )
            .where(*f_filters)
            .order_by(Finding.created_at.desc(), Finding.id.asc())
        ).unique().all()

        return [
            ExportReportItem(
                finding_id=finding.id,
                conversation_id=finding.conversation_id,
                external_conversation_id=ext_id,
                policy_code=finding.policy.code,
                policy_name=finding.policy_version.name,
                policy_category=finding.policy_version.category,
                policy_version_number=finding.policy_version.version_number,
                rule_id=finding.rule_id,
                severity=finding.severity,
                verification_status=finding.status,
                detection_method=finding.detection_method,
                confidence=finding.confidence,
                reason=finding.reason,
                evidence_quotes=[ev.evidence_text for ev in finding.evidence_references],
                created_at=finding.created_at,
            )
            for finding, ext_id in rows
        ]

    def export_csv(self, items: list[ExportReportItem]) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "finding_id",
                "conversation_id",
                "external_conversation_id",
                "policy_code",
                "policy_name",
                "policy_category",
                "policy_version_number",
                "rule_id",
                "severity",
                "verification_status",
                "detection_method",
                "confidence",
                "reason",
                "evidence_quotes",
                "created_at",
            ]
        )
        for item in items:
            writer.writerow(
                [
                    str(item.finding_id),
                    str(item.conversation_id),
                    item.external_conversation_id,
                    item.policy_code,
                    item.policy_name,
                    item.policy_category,
                    item.policy_version_number,
                    item.rule_id,
                    item.severity,
                    item.verification_status,
                    item.detection_method,
                    item.confidence,
                    item.reason,
                    " | ".join(item.evidence_quotes),
                    item.created_at.isoformat(),
                ]
            )
        return buf.getvalue()
