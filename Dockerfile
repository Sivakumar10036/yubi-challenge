# Root container for single-command Yubi submission verification.
# Runs all automated invariant/E2E tests and the sample evaluation benchmark.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=test \
    JWT_SECRET_KEY=docker-eval-only-secret-key-minimum-32-chars-123456 \
    LLM_PROVIDER=disabled \
    ASYNC_INGESTION_DISPATCH=false

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend /workspace/backend
COPY datasets /workspace/datasets

WORKDIR /workspace/backend

CMD ["sh", "-c", "pytest -v && python benchmarks/run_benchmarks.py --count 50 --concurrency 5 --output /tmp/eval_results.json"]
