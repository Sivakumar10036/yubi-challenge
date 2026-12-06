"""Prometheus instrumentation metrics for API, rule engine, AI, and Celery workers."""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "voxguard_http_requests_total",
    "Total HTTP requests served by VoxGuard API",
    ["method", "path", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "voxguard_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

CONVERSATIONS_INGESTED_TOTAL = Counter(
    "voxguard_conversations_ingested_total",
    "Total conversations ingested",
    ["source_system", "idempotent_replay"],
)

FINDINGS_GENERATED_TOTAL = Counter(
    "voxguard_findings_generated_total",
    "Total findings persisted by detection method and severity",
    ["detection_method", "severity"],
)

DETERMINISTIC_LATENCY_MS = Histogram(
    "voxguard_deterministic_evaluation_latency_ms",
    "Deterministic rule engine latency in milliseconds",
    buckets=(1, 2, 5, 10, 25, 50, 100, 250, 500),
)

AI_ANALYSIS_LATENCY_MS = Histogram(
    "voxguard_ai_analysis_latency_ms",
    "AI semantic analysis latency in milliseconds",
    buckets=(10, 50, 100, 250, 500, 1000, 2500, 5000, 15000, 30000),
)

BACKGROUND_JOBS_TOTAL = Counter(
    "voxguard_background_jobs_total",
    "Total background worker job outcomes",
    ["status"],
)


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Render Prometheus metrics payload and content-type header."""
    return generate_latest(), CONTENT_TYPE_LATEST
