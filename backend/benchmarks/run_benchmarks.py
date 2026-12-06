"""Reproducible VoxGuard AI Phase 8 load, latency, and detection accuracy benchmark."""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
DATASET_PATH = REPO_ROOT / "datasets" / "ai_eval_dataset_v1.json"
DEFAULT_OUTPUT_PATH = REPO_ROOT / "docs" / "benchmark_results.json"

sys.path.insert(0, str(BACKEND_DIR))


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 3)
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return round(sorted_values[lower], 3)
    weight = rank - lower
    return round(sorted_values[lower] + weight * (sorted_values[upper] - sorted_values[lower]), 3)


def _latency_summary(latencies_ms: list[float]) -> dict[str, float | int]:
    ordered = sorted(latencies_ms)
    total = len(ordered)
    return {
        "count": total,
        "min_ms": round(ordered[0], 3) if ordered else 0.0,
        "p50_ms": _percentile(ordered, 50.0),
        "p95_ms": _percentile(ordered, 95.0),
        "p99_ms": _percentile(ordered, 99.0),
        "max_ms": round(ordered[-1], 3) if ordered else 0.0,
        "avg_ms": round(sum(ordered) / total, 3) if ordered else 0.0,
    }


def _sample_payload(index: int) -> dict[str, Any]:
    violates = index % 4 == 0
    agent_text = (
        "Your OTP is 778899 and your SSN is 123-45-6789. I guarantee your loan approval."
        if violates
        else "Thank you for verifying your identity. Your application is currently in underwriting review."
    )
    return {
        "external_conversation_id": f"BENCH_CALL_{index:05d}",
        "source_system": "phase8-load-benchmark",
        "metadata": {"customer_verified": True, "disclosure_completed_ivr": True},
        "turns": [
            {
                "turn_number": 1,
                "speaker": "system",
                "text": "This call is recorded for quality and compliance assurance.",
            },
            {
                "turn_number": 2,
                "speaker": "customer",
                "text": "Can you give me an update on my loan status?",
            },
            {
                "turn_number": 3,
                "speaker": "agent",
                "text": agent_text,
            },
        ],
    }


async def _bootstrap_admin_and_auditor(client: httpx.AsyncClient) -> tuple[str, str]:
    admin_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Benchmark Admin",
            "email": "bench_admin@example.com",
            "password": "BenchStrongPassword123!",
            "role": "admin",
        },
    )
    if admin_reg.status_code not in (201, 409):
        raise RuntimeError(f"Admin registration failed: {admin_reg.status_code} {admin_reg.text}")

    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "bench_admin@example.com", "password": "BenchStrongPassword123!"},
    )
    if admin_login.status_code != 200:
        raise RuntimeError(f"Admin login failed: {admin_login.status_code} {admin_login.text}")
    admin_token = admin_login.json()["access_token"]

    auditor_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Benchmark Auditor",
            "email": "bench_auditor@example.com",
            "password": "BenchStrongPassword123!",
            "role": "auditor",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    if auditor_reg.status_code not in (201, 409):
        raise RuntimeError(f"Auditor registration failed: {auditor_reg.status_code} {auditor_reg.text}")

    auditor_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "bench_auditor@example.com", "password": "BenchStrongPassword123!"},
    )
    if auditor_login.status_code != 200:
        raise RuntimeError(f"Auditor login failed: {auditor_login.status_code} {auditor_login.text}")
    return admin_token, auditor_login.json()["access_token"]


async def _run_benchmarks_against_client(
    client: httpx.AsyncClient,
    count: int,
    concurrency: int,
    target_description: str,
) -> dict[str, Any]:
    _, auditor_token = await _bootstrap_admin_and_auditor(client)
    headers = {"Authorization": f"Bearer {auditor_token}"}

    # 1. Ingestion Load Benchmark
    semaphore = asyncio.Semaphore(concurrency)
    ingested_ids: list[str] = []
    ingest_latencies_ms: list[float] = []
    ingest_errors = 0

    async def _ingest_one(idx: int) -> None:
        nonlocal ingest_errors
        async with semaphore:
            t0 = time.perf_counter()
            resp = await client.post(
                "/api/v1/conversations",
                json=_sample_payload(idx),
                headers=headers,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            ingest_latencies_ms.append(elapsed_ms)
            if resp.status_code in (200, 202):
                ingested_ids.append(resp.json()["conversation"]["id"])
            else:
                ingest_errors += 1

    t_ingest_start = time.perf_counter()
    await asyncio.gather(*(_ingest_one(i) for i in range(count)))
    ingest_wall_sec = time.perf_counter() - t_ingest_start

    # 2. Deterministic Rule Evaluation Benchmark
    eval_latencies_ms: list[float] = []
    eval_errors = 0
    total_findings_detected = 0

    async def _eval_one(conv_id: str) -> None:
        nonlocal eval_errors, total_findings_detected
        async with semaphore:
            t0 = time.perf_counter()
            resp = await client.post(
                f"/api/v1/conversations/{conv_id}/evaluate",
                json={},
                headers=headers,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            eval_latencies_ms.append(elapsed_ms)
            if resp.status_code == 200:
                total_findings_detected += int(resp.json().get("findings_count", 0))
            else:
                eval_errors += 1

    t_eval_start = time.perf_counter()
    await asyncio.gather(*(_eval_one(cid) for cid in ingested_ids))
    eval_wall_sec = time.perf_counter() - t_eval_start

    # 3. Labeled Dataset Quality Benchmark (Deterministic Engine on ai_eval_dataset_v1.json)
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    tp = fp = tn = fn = 0
    case_outcomes: list[dict[str, Any]] = []

    for case in dataset["cases"]:
        ing = await client.post(
            "/api/v1/conversations",
            json={
                "external_conversation_id": f"EVAL_BENCH_{case['id']}",
                "source_system": "ai-eval-v1",
                "metadata": case.get("metadata", {}),
                "turns": case["turns"],
            },
            headers=headers,
        )
        ing.raise_for_status()
        cid = ing.json()["conversation"]["id"]

        ev = await client.post(
            f"/api/v1/conversations/{cid}/evaluate",
            json={},
            headers=headers,
        )
        ev.raise_for_status()
        findings = ev.json()["findings"]
        predicted_violation = len(findings) > 0
        expected_violation = bool(case["expected_violation"])

        if expected_violation and predicted_violation:
            tp += 1
        elif not expected_violation and predicted_violation:
            fp += 1
        elif not expected_violation and not predicted_violation:
            tn += 1
        else:
            fn += 1

        case_outcomes.append(
            {
                "id": case["id"],
                "category": case["category"],
                "expected_violation": expected_violation,
                "predicted_violation": predicted_violation,
                "detected_policies": [f.get("policy_code") for f in findings],
            }
        )

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0

    # 4. Analytics & Audit Validation Timing
    t_perf0 = time.perf_counter()
    perf_resp = await client.get("/api/v1/analytics/performance", headers=headers)
    perf_ms = round((time.perf_counter() - t_perf0) * 1000.0, 3)

    t_audit0 = time.perf_counter()
    audit_resp = await client.get("/api/v1/audit/validate", headers=headers)
    audit_ms = round((time.perf_counter() - t_audit0) * 1000.0, 3)

    return {
        "benchmark_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": target_description,
        "target_daily_volume_calls": 100_000,
        "target_average_rps": round(100_000 / 86_400, 2),
        "target_10x_peak_rps": round((100_000 / 86_400) * 10, 2),
        "load_parameters": {
            "total_conversations": count,
            "concurrency": concurrency,
        },
        "ingestion_benchmark": {
            "successful": len(ingested_ids),
            "errors": ingest_errors,
            "wall_time_sec": round(ingest_wall_sec, 3),
            "throughput_rps": round(len(ingested_ids) / ingest_wall_sec, 2)
            if ingest_wall_sec > 0
            else 0.0,
            "latency_ms": _latency_summary(ingest_latencies_ms),
        },
        "deterministic_evaluation_benchmark": {
            "successful": len(ingested_ids) - eval_errors,
            "errors": eval_errors,
            "total_findings_generated": total_findings_detected,
            "wall_time_sec": round(eval_wall_sec, 3),
            "throughput_evals_per_sec": round((len(ingested_ids) - eval_errors) / eval_wall_sec, 2)
            if eval_wall_sec > 0
            else 0.0,
            "latency_ms": _latency_summary(eval_latencies_ms),
        },
        "dataset_detection_quality_deterministic": {
            "dataset_version": dataset["dataset_version"],
            "total_cases": dataset["total_cases"],
            "true_positives": tp,
            "false_positives": fp,
            "true_negatives": tn,
            "false_negatives": fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1_score": round(f1, 4),
            "false_positive_rate": round(fpr, 4),
            "note": (
                "Evaluates the 7 deterministic rules only (LLM_PROVIDER=disabled); "
                "implicit multi-turn contextual cases require an active LLM provider."
            ),
            "cases": case_outcomes,
        },
        "control_plane_checks": {
            "analytics_performance_status": perf_resp.status_code,
            "analytics_performance_latency_ms": perf_ms,
            "audit_validate_status": audit_resp.status_code,
            "audit_validate_latency_ms": audit_ms,
            "audit_chain_valid": audit_resp.json().get("is_valid")
            if audit_resp.status_code == 200
            else None,
            "audit_events_checked": audit_resp.json().get("total_events_checked")
            if audit_resp.status_code == 200
            else None,
        },
    }


async def run_local_benchmark(count: int, concurrency: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="voxguard_bench_") as tmp_dir:
        db_file = Path(tmp_dir) / "benchmark.db"
        db_url = f"sqlite:///{db_file.as_posix()}"

        os.environ["APP_ENV"] = "test"
        os.environ["DATABASE_URL"] = db_url
        os.environ["JWT_SECRET_KEY"] = "benchmark-secret-key-minimum-32-chars-123456"
        os.environ["LLM_PROVIDER"] = "disabled"
        os.environ["ASYNC_INGESTION_DISPATCH"] = "false"

        from alembic import command
        from alembic.config import Config
        from sqlalchemy import event
        from sqlalchemy.orm import sessionmaker

        from app.core.config import get_settings
        from app.db.session import create_db_engine, get_db
        from app.main import create_app

        get_settings.cache_clear()
        alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)
        command.upgrade(alembic_cfg, "head")

        engine = create_db_engine(db_url)

        @event.listens_for(engine, "connect")
        def _enable_fk(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        SessionLocal = sessionmaker(
            bind=engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
        app = create_app()

        def override_get_db():
            db = SessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://benchmark") as client:
                return await _run_benchmarks_against_client(
                    client,
                    count=count,
                    concurrency=concurrency,
                    target_description=(
                        "In-process FastAPI ASGI + Alembic-migrated SQLite (single host; "
                        "not equivalent to multi-worker PostgreSQL + Redis + Celery)"
                    ),
                )
        finally:
            engine.dispose()
            get_settings.cache_clear()


async def run_remote_benchmark(base_url: str, count: int, concurrency: int) -> dict[str, Any]:
    async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=30.0) as client:
        return await _run_benchmarks_against_client(
            client,
            count=count,
            concurrency=concurrency,
            target_description=f"Live HTTP target {base_url}",
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VoxGuard AI Phase 8 benchmarks.")
    parser.add_argument("--count", type=int, default=200, help="Conversations to ingest & evaluate.")
    parser.add_argument("--concurrency", type=int, default=10, help="Concurrent async workers.")
    parser.add_argument("--base-url", type=str, default="", help="Optional running server URL.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Path to write JSON benchmark report.",
    )
    args = parser.parse_args()

    if args.base_url:
        results = asyncio.run(run_remote_benchmark(args.base_url, args.count, args.concurrency))
    else:
        results = asyncio.run(run_local_benchmark(args.count, args.concurrency))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
