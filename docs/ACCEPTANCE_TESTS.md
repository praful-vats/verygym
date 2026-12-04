# Acceptance tests

## Milestone 1

Run `uv sync --all-groups`, `uv run ruff check .`, `uv run mypy contracts orchestrator qc_engine tasks cli`, and `uv run pytest tests/unit -q`.

On a supported Linux runner, run `docker compose up -d --build`, `docker compose exec api alembic upgrade head`, `uv run verigym doctor --strict`, `uv run pytest tests/integration/test_sandbox.py -q`, `uv run pytest tests/security -q`, `make smoke`, and `docker compose ps`.

The gate requires a real container, all four real tools, effective isolation and quotas, one independently verified reference task, an authoritative trace, and observed cleanup.

## Subsequent milestones

2. Validate all twenty tasks, their private checks, and their replay and rollback declarations on real services.
3. Measure held-out QC outcomes, test positive and negative training eligibility, and validate JSONL and Parquet output.
4. Verify browser flows against persisted data and exercise SSE, resource admission, worker recovery, load, and cleanup.
5. Run reference and externally authorized model campaigns, generate reports, and verify the release from a fresh supported host.

Record actual outcomes and distinguish acceptance gates from component tests in BUILD_STATUS.md.
