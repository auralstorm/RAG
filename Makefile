.PHONY: install dev-backend dev-worker dev-worker-beat dev-chat dev-admin lint format-check typecheck test build check contracts contracts-check infra-up infra-down infra-status infra-init infra-reset infra-test frontend-e2e db-upgrade db-current poc-search poc-storage poc-models poc-models-call

PROFILE ?= development

install:
	uv sync --locked
	pnpm install --frozen-lockfile

dev-backend:
	uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --no-proxy-headers --no-access-log --log-config backend/logging.json

dev-worker:
	uv run --locked celery -A app.workers.celery_app:celery_app worker --loglevel=INFO --queues=ingestion,evaluation,cleanup --concurrency=2

dev-worker-beat:
	uv run --locked celery -A app.workers.celery_app:celery_app beat --loglevel=INFO

dev-chat:
	pnpm dev:chat

dev-admin:
	pnpm dev:admin

lint:
	uv run --locked ruff check backend scripts
	pnpm lint

format-check:
	uv run --locked ruff format --check backend scripts
	pnpm format:check
	pnpm exec prettier --check infra/compose/*.yaml

typecheck:
	uv run --locked pyright
	pnpm typecheck

test:
	uv run --locked pytest
	pnpm test

build:
	pnpm build

contracts:
	uv run --locked python scripts/contracts.py

contracts-check:
	uv run --locked python scripts/contracts.py --check

check: lint format-check typecheck test build contracts-check
	uv run --locked python scripts/check_repository.py
	git diff --check

infra-up:
	uv run --locked python scripts/infrastructure.py up --profile $(PROFILE)

infra-down:
	uv run --locked python scripts/infrastructure.py down --profile $(PROFILE)

infra-status:
	uv run --locked python scripts/infrastructure.py status --profile $(PROFILE)

infra-init:
	uv run --locked python scripts/infrastructure.py init --profile $(PROFILE)

infra-reset:
	uv run --locked python scripts/infrastructure.py reset --profile $(PROFILE) --confirm-reset

infra-test:
	uv run --locked pytest -m 'infrastructure and not frontend_e2e' -v

frontend-e2e:
	uv run --locked pytest backend/tests/test_frontend_browser.py -m frontend_e2e -s -q --tb=short

db-upgrade:
	ENTERPRISE_RAG_INFRA_PROFILE=$(PROFILE) uv run --locked python -m scripts.migrate_database upgrade

db-current:
	ENTERPRISE_RAG_INFRA_PROFILE=$(PROFILE) uv run --locked python -m scripts.migrate_database current

poc-search:
	uv run --locked python scripts/poc/search.py

poc-storage:
	uv run --locked python scripts/poc/storage.py

poc-models:
	ENTERPRISE_RAG_INFRA_PROFILE=$(PROFILE) uv run --locked python -m scripts.poc.models

poc-models-call:
	ENTERPRISE_RAG_INFRA_PROFILE=$(PROFILE) uv run --locked python -m scripts.poc.models --invoke
