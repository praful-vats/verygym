.PHONY: doctor up down migrate check test test-unit test-integration test-security smoke

doctor:
	docker compose exec worker verigym doctor --strict
up:
	docker compose up -d --build
down:
	docker compose down
migrate:
	docker compose exec api alembic upgrade head
check:
	uv run ruff check .
	uv run mypy contracts orchestrator qc_engine tasks cli
test:
	uv run pytest -q
test-unit:
	uv run pytest tests/unit -q
test-integration:
	uv run pytest tests/integration -q
test-security:
	uv run pytest tests/security -q
smoke:
	uv run python scripts/smoke.py
