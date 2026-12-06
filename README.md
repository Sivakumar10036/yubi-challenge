# VoxGuard AI – Enterprise AI Voice Agent Safety & Invariant Verification Platform

Project Name: VoxGuard AI

GitHub Repository: https://github.com/Sivakumar10036/yubi-challenge

Yubi Engineering Campus Challenge: Problem Statement 4 – AI Voice Agent Safety & Invariant Verification

Candidate Name: Siva Kumar

Institution: VIT AP UNIVERSITY

College Roll Number: 23BCE9372

---

## 1. Project Overview

VoxGuard AI is an enterprise-grade AI Voice Agent Safety and Invariant Verification Platform designed to audit autonomous voice-agent conversation transcripts for policy violations, unauthorized commitments, and safety breaches.

The platform combines deterministic safety guardrails, LangChain/LangGraph semantic analysis, Celery/Redis asynchronous processing, human verification workflows, an append-only tamper-evident audit trail, and Prometheus/Grafana observability.

It aims to continuously monitor, evaluate, and validate AI voice agents handling large-scale conversations while ensuring compliance with predefined policies and safety requirements.

- Problem Statement: Problem 4 – AI Voice Agent Safety & Invariant Verification
- Design Target: 100,000 daily calls

For detailed technical information, refer to:

- [SUBMISSION.md](SUBMISSION.md)
- [AI_ASSISTANCE_LOG.md](AI_ASSISTANCE_LOG.md)
- [Benchmark Results](docs/benchmark_results.json)

---

## 2. Key Features

- Deterministic Safety Engine: Detects policy violations using predefined rules and safety conditions.
- AI Semantic Analysis: Uses LangChain and LangGraph for contextual conversation analysis.
- Policy Violation Detection: Identifies unsafe responses and violations of predefined policies.
- Unauthorized Commitment Detection: Detects commitments made by voice agents without proper authorization.
- Asynchronous Processing: Uses Celery and Redis to process conversations in the background.
- Human Verification: Supports manual review and verification of detected findings.
- Tamper-Evident Audit Trail: Maintains an append-only record of system activities and review actions.
- Performance Monitoring: Provides Prometheus metrics and Grafana dashboards.
- Analytics and Reporting: Tracks findings, conversation status, detection methods, and processing performance.
- Security: Implements JWT authentication, role-based access control, password hashing, and token revocation.

---

## 3. Technology Stack

| Component | Technologies |
|---|---|
| Backend | Python 3.11, FastAPI |
| Frontend | React 18, TypeScript, Vite |
| Styling | Tailwind CSS |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database Migrations | Alembic |
| AI Integration | LangChain, LangGraph |
| Background Processing | Celery |
| Message Broker | Redis |
| Authentication | JWT, Argon2id |
| Validation | Pydantic v2 |
| Testing | Pytest, HTTPX |
| Monitoring | Prometheus, Grafana |
| Containerization | Docker, Docker Compose |
| Benchmarking | Custom Python Benchmark Suite |

---

## 4. Project Architecture

The platform follows a modular architecture consisting of frontend, backend, database, asynchronous workers, AI analysis, and monitoring services.

### System Workflow

1. Voice-agent conversation transcripts are submitted to the platform.
2. FastAPI receives and validates the conversation data.
3. Conversation records and background jobs are stored in PostgreSQL.
4. Redis acts as the message broker for asynchronous processing.
5. Celery workers process the submitted conversations.
6. The deterministic rule engine checks for policy violations and safety breaches.
7. LangChain/LangGraph performs semantic analysis when enabled.
8. Detected findings are stored with supporting evidence.
9. Human reviewers can verify, reject, or investigate detected findings.
10. Audit events and performance metrics are maintained for monitoring and reporting.

### Architecture Flow

```text
       Voice Agent Conversations
                  |
                  v
               FastAPI API
                  |
                  v
           PostgreSQL Database
                  |
                  v
              Redis Broker
                  |
                  v
             Celery Workers
                  |
           +------+------+
           |             |
           v             v
      Rule Engine    AI Analysis
                         |
                      LangGraph
           |             |
           +------+------+
                  |
                  v
            Safety Findings
                  |
                  v
           Human Verification
                  |
                  v
              Audit Trail
                  |
                  v
           Analytics & Reports
                  |
                  v
           Prometheus/Grafana
```

---

## 5. Project Structure

```text
yubi-challenge/
│
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── auth/
│   │   ├── components/
│   │   ├── pages/
│   │   └── types/
│   ├── Dockerfile
│   ├── nginx.conf
│   └── package.json
│
├── backend/
│   ├── alembic/
│   ├── app/
│   │   ├── ai/
│   │   ├── api/
│   │   ├── core/
│   │   ├── db/
│   │   ├── dependencies/
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── rules/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── workers/
│   │   ├── tests/
│   │   └── main.py
│   ├── benchmarks/
│   ├── Dockerfile
│   ├── requirements.in
│   └── requirements.txt
│
├── datasets/
│   ├── generate_ai_eval_dataset.py
│   └── ai_eval_dataset_v1.json
│
├── docs/
│   ├── prometheus.yml
│   ├── benchmark_results.json
│   └── grafana/
│
├── .dockerignore
├── .env.example
├── .gitignore
├── AI_ASSISTANCE_LOG.md
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── README.md
└── SUBMISSION.md
```

---

## 6. Asynchronous Processing & Scalability

### Design Target: 100,000 Calls Per Day

The system is designed with an asynchronous processing architecture to handle a high volume of voice-agent conversations.

- Average expected throughput: Approximately 1.16 calls per second.
- Expected peak throughput under a 5x–10x peak assumption: Approximately 6–12 calls per second.
- FastAPI handles incoming requests.
- PostgreSQL stores conversation and job information.
- Redis manages background task queues.
- Celery workers perform asynchronous analysis.

### Reliability Mechanisms

- Idempotency keys prevent duplicate processing.
- Exponential backoff supports retryable failures.
- Failed jobs are moved to a dead-letter state.
- Redis failures are recorded for visibility.
- Manual job recovery is supported.

Note: The 100,000 daily calls figure is a design target and should not be interpreted as independently demonstrated production capacity.

---

## 7. AI Safety & Invariant Verification

The platform uses a hybrid safety verification approach.

### Deterministic Rule Engine

The deterministic engine evaluates conversations against predefined safety rules to identify policy violations and unauthorized commitments.

### AI Semantic Analysis

LangChain and LangGraph provide contextual analysis to identify potential safety issues that may require semantic understanding.

### Human Verification

Human reviewers can examine detected findings, inspect evidence, and record verification decisions.

### Audit Trail

The system maintains an append-only audit trail to support traceability and accountability.

---

## 8. Analytics & Observability

The platform provides analytics and monitoring capabilities.

- Conversation statistics.
- Findings categorized by severity.
- Policy violation tracking.
- Verified and false-positive findings.
- Background job monitoring.
- Processing latency measurements.
- Performance metrics through Prometheus.
- Visualization through Grafana dashboards.

---

## 9. Implemented API Endpoints

### Operations

- `GET /health`
- `GET /metrics`

### Authentication

- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`

### Conversations & Analysis

- `POST /api/v1/conversations`
- `POST /api/v1/conversations/batch`
- `GET /api/v1/conversations`
- `GET /api/v1/conversations/{id}`
- `POST /api/v1/conversations/{id}/evaluate`
- `POST /api/v1/conversations/{id}/analyze`
- `GET /api/v1/analysis/{analysis_run_id}`

### Policies & Findings

- `POST/GET /api/v1/policies`
- `GET/PUT /api/v1/policies/{id}`
- `GET /api/v1/policies/{id}/versions`
- `GET /api/v1/policies/{id}/versions/{vid}`
- `GET /api/v1/findings`
- `GET /api/v1/findings/{id}`

### Human Review

- `GET /api/v1/reviews`
- `GET /api/v1/reviews/{finding_id}`
- `POST /api/v1/reviews/{finding_id}/assign`
- `POST /api/v1/reviews/{finding_id}/release`
- `POST /api/v1/reviews/{finding_id}/start`
- `POST /api/v1/reviews/{finding_id}/decision`
- `POST /api/v1/reviews/{finding_id}/reopen`

### Audit Trail

- `GET /api/v1/audit/events`
- `GET /api/v1/audit/findings/{finding_id}`
- `GET /api/v1/audit/validate`

### Jobs & Analytics

- `GET /api/v1/jobs`
- `GET /api/v1/jobs/{job_id}`
- `POST /api/v1/jobs/{job_id}/retry`
- `GET /api/v1/analytics/overview`
- `GET /api/v1/analytics/performance`
- `GET /api/v1/analytics/export`

---

## 10. Installation & Setup

### Prerequisites

Install the following:

- Python 3.11
- Node.js 22
- Docker Desktop
- Git
- GNU Make (optional, for Makefile commands)

### Step 1: Clone the Repository

```bash
git clone https://github.com/Sivakumar10036/yubi-challenge.git

cd yubi-challenge
```

### Step 2: Configure Environment Variables

Copy the example environment file:

```powershell
Copy-Item .env.example .env
```

Update the required configuration values in `.env`.

Never commit actual API keys, passwords, or secret credentials.

### Step 3: Start the Application Using Docker

Make sure Docker Desktop is running.

Execute:

```bash
docker compose up --build
```

This starts the configured application services, including the backend, frontend, PostgreSQL, Redis, Celery, Prometheus, and Grafana.

### Step 4: Access the Application

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| API Documentation | http://localhost:8000/docs |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3001 |

---

## 11. Development Commands (Windows)

### Backend Setup

```powershell
cd backend

python -m venv .venv

.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

### Apply Database Migrations

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### Run Backend Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Run Backend Server

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend Setup

Open another terminal:

```powershell
cd frontend

npm install

npm run dev
```

### Build Frontend

```powershell
npm run typecheck

npm run build
```

---

## 12. Testing & Benchmarking

The project includes automated tests and a sample evaluation dataset.

### Run Benchmark

```powershell
.\.venv\Scripts\python.exe benchmarks/run_benchmarks.py --count 200 --concurrency 10
```

### One-Command Evaluation

The repository provides a Docker-based evaluation routine:

```bash
docker build -t voxguard-eval .

docker run --rm voxguard-eval
```

This builds the evaluation container and executes its configured test and benchmark routine.

Benchmark results are maintained in:

`docs/benchmark_results.json`

---

## 13. Evaluation Focus

The project addresses the four major evaluation pillars of the Yubi Engineering Campus Challenge:

1. Correctness & System Invariants (35%): Validating system behavior against safety rules, edge cases, and unexpected inputs.
2. Software Engineering Rigor & Maintainability (25%): Modular architecture, reproducible builds, documentation, and automated testing.
3. Performance Optimization & Quantitative Depth (20%): Measuring processing latency, throughput, and detection performance.
4. Technical Defense & Architectural Mastery (20%): Explaining architectural decisions, implementation details, and engineering trade-offs.

---

## 14. AI Assistance & Development Transparency

AI development tools are permitted under the Yubi Engineering Campus Challenge guidelines.

The project maintains an AI assistance audit log documenting the AI tools used during development, their contributions, identified limitations, and the corrections made following technical verification.

Refer to [AI_ASSISTANCE_LOG.md](AI_ASSISTANCE_LOG.md).

---

## 15. Submission Information

| Field | Details |
|---|---|
| Candidate Name | Siva Kumar |
| Institution | VIT AP UNIVERSITY |
| College Roll Number | 23BCE9372 |
| Problem Statement | Problem 4 – AI Voice Agent Safety & Invariant Verification |
| Project Name | VoxGuard AI |
| GitHub Repository | https://github.com/Sivakumar10036/yubi-challenge |
| Target Commit SHA | a1cb002d3fec24d0a363d1bce4ffd10ab30c91e4 |