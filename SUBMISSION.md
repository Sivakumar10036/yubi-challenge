# Submission – Problem 4: AI Voice Agent Safety & Invariant Verification

Candidate Name: Siva Kumar

Institution & Roll Identifier: VIT AP UNIVERSITY | 23BCE9372

GitHub Repository Link: https://github.com/Sivakumar10036/yubi-challenge

Target Commit Hash: a1cb002d3fec24d0a363d1bce4ffd10ab30c91e4

## 1. Problem Definition

Enterprise voice agents handling 100,000+ daily financial calls create regulatory, privacy, and financial liability risks if agents leak OTPs/SSNs, issue unauthorized loan commitments, omit disclosures, or respond abusively. Keyword matchers trigger false positives on safe negations ("I cannot guarantee your loan"), while standalone LLM judges suffer prompt injection, non-determinism, and latency bottlenecks. VoxGuard AI resolves this via deterministic invariants, isolated semantic analysis, human verification, and tamper-evident auditing.

## 2. Solution Approach with Use Case

1. Ingest: Call gateways post transcripts to `POST /api/v1/conversations` (idempotent `202 Accepted` queued to Celery/Redis).
2. Dual-Layer Audit: Seven deterministic rules run immediately; a replaceable LangGraph workflow escalates multi-turn/ambiguous cases to an LLM.
3. Human Triage: Reviewers claim findings (`/reviews`), inspect cited turns, and record `VERIFY`, `MARK_FALSE_POSITIVE`, or `DISMISS` outcomes.
4. Audit & Export: Auditors validate the SHA-256 hash chain and export CSV/JSON evidence.

Trade-off: Selected a modular monolith (FastAPI + PostgreSQL + Celery/Redis) over microservices to avoid distributed-transaction complexity while retaining horizontal Celery scaling.

## 3. User Interface Design

Built an enterprise dark-navy (`#0f172a`) and neutral-light (`#f8fafc`) React 18 + TypeScript + Tailwind SPA (`frontend/`) wired to REST APIs: Executive Dashboard (Recharts KPI/throughput/severity visualizations), Conversation Explorer (transcript ingestion modal + cited-turn highlights), Finding Dossier, Versioned Policy Editor, Optimistic-Locked Human Review Queue, Performance/Job Monitor, and CSV/JSON Audit Reports.

## 4. System Architecture & Technical Approach

- Domain Formulation: A conversation \(C = \{t_1, \dots, t_n\}\) is evaluated against active pinned policy versions \(P_v\) via a deterministic evaluator \(E_{det}(C, P_v)\) followed optionally by semantic judge \(E_{ai}(C, P_v)\) under invariant \(E_{ai} \not\subseteq \text{overwrite}(E_{det})\).
- Primitives & Stack: FastAPI + Pydantic v2 enforce strict schema/payload bounds; PostgreSQL 16 (JSONB + partial unique indexes) stores immutable transcripts, pinned `policy_snapshot_json`, and hash-chained `audit_events`; Redis handles Celery brokering (`acks_late`, `prefetch=1`), JWT `jti` revocation, and rate limiting; LangChain/LangGraph orchestrates replaceable structured-output LLM nodes (`google_genai`, `openai`, or `disabled`).

## 5. Invariants, Concurrency & Edge Conditions

- Non-Negotiable Invariants:
  1. Transcripts are immutable post-ingestion.
  2. Deterministic findings take strict precedence over AI outputs.
  3. Evidence references must cite verified turn IDs within the same conversation (composite FK enforced).
  4. `audit_events` is append-only (DB triggers block `UPDATE`/`DELETE`) with SHA-256 chaining (`previous_hash -> event_hash`).
  5. Idempotency keys (`ingest:<id>:<fp>`) prevent duplicate Celery findings.

- Concurrency & Adversarial Coverage: Tested concurrent evaluations, `version_lock` 409 conflict rejection during simultaneous human reviews, prompt-injection neutralization in `ai-eval-v1`, negation/masking false-positive guards, and broker failure visibility across 43 pytest cases.

## 6. Empirical Benchmarks & Performance Metrics

Executed via `backend/benchmarks/run_benchmarks.py --count 200 --concurrency 10` (`docs/benchmark_results.json`):

- Environment: In-process FastAPI ASGI + Alembic-migrated SQLite on a single host, `LLM_PROVIDER=disabled`, `ASYNC_INGESTION_DISPATCH=false` (100k calls/day cluster capacity is projected, not multi-node measured).
- Ingestion (N=200, 10 workers): 78.12 req/s (0 errors), P50 117.74 ms, P95 193.11 ms, P99 203.34 ms.
- Deterministic Evaluation (7 policies, 100 findings): 35.07 evals/s (0 errors), P50 276.30 ms, P95 460.66 ms, P99 565.04 ms.
- Quality (`ai-eval-v1`, 16 cases, rules-only): Precision 1.00, False Positive Rate 0.00, Recall 0.4444 (the 5 misses are multi-turn/injection cases designed for Phase 4 LLM mode).
- Control Plane: `/audit/validate` verified 104 events in 12.27 ms (`is_valid=true`).

## 7. Trade-Off Analysis & Scalability Limits

- Trade-Offs: Synchronous deterministic writes guarantee transactional audit integrity (`audit_events` row locking) at the cost of per-event serialization under heavy write bursts.
- 10× Scale Bottlenecks & Remediation: 100k calls/day equals 1.16 calls/s (11.57 calls/s at 10× peak). Measured deterministic throughput (35.07/s) clears 10× peak on a single node, but external LLM latency (1–4 s/call) bottlenecks semantic checks, and global sequential `audit_events` locks contend at high concurrency. Remediation: Redis-buffered batch workers, LLM escalation triage skipping low-risk calls, and partitioned per-tenant audit chains.

## 8. AI Assistance Audit Log (Mandatory)

- Tools Used: Antigravity agentic AI assistant + Claude/Gemini models for scaffolding FastAPI routes, SQLAlchemy/Alembic schemas, LangGraph workflows, React UI, and benchmark scripts, with human architectural direction and test gates.

- Flaws Caught & Fixed:
  1. PostgreSQL Migration Bug: AI omitted `op.f(...)` in `20261205_0004_review_and_audit.py`, causing SQLAlchemy naming conventions to double-prefix `ck_findings_ck_findings_finding_status_valid` and crash PostgreSQL startup (`UndefinedObject`). Diagnosed via Docker logs and fixed using `op.f(...)`.
  2. UI/Backend Enum Drift: Phase 7 UI filters initially used `"open"`/`"privacy"` instead of backend `FindingStatus` (`"review_required"`, `"verified"`) and `PolicyCategory` (`"privacy_violation"`). Caught by Phase 8 E2E assertions (`422`/`KeyError`) and aligned across `frontend/src/`.

---

Project: VoxGuard AI

Selected Problem: Problem 4 – AI Voice Agent Safety & Invariant Verification

Repository: https://github.com/Sivakumar10036/yubi-challenge