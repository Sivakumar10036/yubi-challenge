.PHONY: migrate test run demo benchmark frontend-dev frontend-build docker-up docker-down

migrate:
	cd backend && .venv/Scripts/python.exe -m alembic upgrade head

test:
	cd backend && .venv/Scripts/python.exe -m pytest -v

demo:
	cd backend && .venv/Scripts/python.exe -m pytest -v && .venv/Scripts/python.exe benchmarks/run_benchmarks.py --count 50 --concurrency 5

run:
	cd backend && .venv/Scripts/python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

benchmark:
	cd backend && .venv/Scripts/python.exe benchmarks/run_benchmarks.py --count 200 --concurrency 10

frontend-dev:
	cd frontend && npm run dev

frontend-build:
	cd frontend && npm run typecheck && npm run build

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down
