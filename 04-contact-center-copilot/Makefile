.PHONY: install run test lint fmt security evals evals-pg simulate kb schema openapi docker up down

install:
	pip install -r requirements.lock && pip install -e ".[dev,pg]"

run:
	uvicorn copilot.main:app --reload --port 8000

test:
	pytest --cov=copilot --cov-report=term-missing --cov-fail-under=90

lint:
	ruff check . && ruff format --check .

fmt:
	ruff format . && ruff check --fix .

security:
	bandit -r copilot -ll && pip-audit -r requirements.lock

evals:
	copilot eval --gate

# Needs PostgreSQL with pgvector, e.g. `docker compose up -d db`.
evals-pg:
	copilot eval --gate --store pgvector --pg-dsn postgresql://postgres:postgres@localhost:5432/copilot

simulate:
	copilot simulate --call evals/calls/01_fiber_los_red.yaml

kb:
	python scripts/generate_kb.py

schema:
	copilot schema

openapi:
	python scripts/export_openapi.py

docker:
	docker build -t contact-center-copilot:local .

up:
	cp -n .env.example .env || true
	docker compose up --build -d

down:
	docker compose down
