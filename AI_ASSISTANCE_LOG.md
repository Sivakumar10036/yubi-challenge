# AI Assistance & Engineering Verification Log — VoxGuard AI

This document records how AI coding assistance was used across Phases 1–8 of **VoxGuard AI**, alongside the concrete human-directed verification gates, architectural decisions, and bugs caught through testing.

## 1. Division of Ownership
- **System Architecture & Scope Control (Human-Directed):** Selected a maintainable modular monolith (FastAPI + PostgreSQL + Celery/Redis + React SPA) instead of distributed microservices, prioritized strict data/audit invariants over keyword heuristics, and required honest benchmark reporting (no fabricated 100k cluster claims).
- **AI Assistance Scope:** Drafted boilerplate Pydantic schemas, SQLAlchemy ORM models, Alembic migrations (`0001`–`0005`), rule implementations, LangGraph nodes, React/Tailwind UI views, Docker configs, and pytest/benchmark harnesses.
- **Verification Standard:** Every phase concluded only after executing automated checks (`pytest`, Alembic migrations, offline PostgreSQL DDL checks, `tsc --noEmit`, `vite build`, and live API benchmark runs).

## 2. Bugs & Mismatches Caught by Verification

| Stage | Issue Caught During Verification | Root Cause & Fix Applied |
| --- | --- | --- |
| **Phase 2–5 Migrations** | `alembic` timestamp/UUID edge cases between SQLite tests and PostgreSQL DDL | Implemented `UTCDateTime` custom SQLAlchemy `TypeDecorator` and verified offline `alembic upgrade head --sql` targeting PostgreSQL alongside live SQLite runs. |
| **Phase 5 Audit Trail** | Concurrent finding review mutations needed deterministic serialization without race overwrites | Enforced `version_lock` optimistic locking on `Finding`, rollback-safe transactions, and sequential SHA-256 hash chaining (`previous_hash` -> `event_hash`). |
| **Phase 7 Build** | `@types/react-dom@18.3.12` unavailable on npm and missing Vite `ImportMeta.env` types | Adjusted `@types/react-dom` to `^18.3.1`, added `frontend/src/vite-env.d.ts`, and verified clean `tsc -b && vite build`. |
| **Phase 8 E2E Integration** | Frontend `PolicyCategory` & `FindingStatus` filter dropdown values mismatched backend enums (`"privacy"` vs `"privacy_violation"`, `"open"` vs `"review_required"`/`"verified"`) | Caught immediately via `test_full_end_to_end_enterprise_compliance_workflow` `422` & `KeyError` assertions; aligned `frontend/src/types/api.ts`, `Badges.tsx`, `PolicyManagementPage.tsx`, `FindingExplorerPage.tsx`, `HumanReviewQueuePage.tsx`, and `AuditReportsPage.tsx` with backend `StrEnum` contracts and rebuilt. |
| **Phase 8 Benchmark Script** | Initial load script sample text triggered `0` findings (`PII`/`commitment` patterns didn't fire) and `email-validator` rejected `.local` addresses | Switched test identities to `@example.com` and crafted realistic violating call turns for 25% of load calls so `run_benchmarks.py` exercised `100` persisted findings, evidence quotes, and `104` audit chain validations. |

## 3. UI & Accessibility Standards Applied
Frontend implementation consulted the `modern-web-guidance` baseline prior to coding:
- Native `<dialog>` modals (`showModal()`), preventing duplicate ARIA dialog attributes and scroll bleed.
- Container-query responsive tables (`<section>` / `role="region"` + `<caption>` + `scope="col"`).
- Semantic form landmarks (`<search>`, explicit `<label htmlFor>`, `autocomplete="username"` / `current-password`, blur/submit validation).
- Single `<main>` landmark, skip link, keyboard focus rings, and `aria-live` status/alert regions.
