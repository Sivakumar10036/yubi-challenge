"""Pydantic schemas for Analytics, Performance Monitoring, and Report Export."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class CountBreakdownItem(BaseModel):
    key: str
    count: int


class ThroughputBucketItem(BaseModel):
    date: str
    conversations_count: int
    findings_count: int


class AnalyticsOverviewResponse(BaseModel):
    total_conversations: int
    conversations_pending_analysis: int
    conversations_completed: int
    conversations_failed: int
    total_findings: int
    verified_violations: int
    false_positives: int
    dismissed_findings: int
    pending_review_findings: int
    violations_by_category: list[CountBreakdownItem]
    violations_by_severity: list[CountBreakdownItem]
    detection_method_distribution: list[CountBreakdownItem]
    throughput_over_time: list[ThroughputBucketItem]


class LatencyPercentilesRead(BaseModel):
    p50_ms: float
    p95_ms: float
    p99_ms: float
    avg_ms: float
    sample_count: int


class WorkerStatusRead(BaseModel):
    status: Literal["online", "offline", "unavailable"]
    active_workers: int
    concurrency_configured: int


class AnalyticsPerformanceResponse(BaseModel):
    deterministic_latency: LatencyPercentilesRead
    ai_latency: LatencyPercentilesRead
    queue_backlog: int
    running_jobs: int
    failed_jobs: int
    completed_jobs: int
    total_jobs: int
    failure_rate: float
    worker_status: WorkerStatusRead


class ExportReportItem(BaseModel):
    finding_id: UUID
    conversation_id: UUID
    external_conversation_id: str
    policy_code: str
    policy_name: str
    policy_category: str
    policy_version_number: int
    rule_id: str
    severity: str
    verification_status: str
    detection_method: str
    confidence: float
    reason: str
    evidence_quotes: list[str]
    created_at: datetime
