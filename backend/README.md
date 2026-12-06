# VoxGuard AI – Backend (Phases 2–3)

FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL backend with Policy Management & Deterministic Rule Engine.

## Setup

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

Copy `../.env.example` to `.env` (or `../.env`) and set `JWT_SECRET_KEY` and `DATABASE_URL`.

## Database Migrations

```bash
cd backend
alembic upgrade head
```

Offline PostgreSQL DDL inspection:

```bash
cd backend
alembic -x db_url=postgresql+psycopg://voxguard:password@localhost:5432/voxguard upgrade head --sql
```

## Running the API Server

```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive OpenAPI documentation is available at:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`
- Health probe: `http://localhost:8000/health`

## Running Tests

```bash
cd backend
pytest -v
```
