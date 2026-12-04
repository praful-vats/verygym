# VeriGym build status

**Milestone 1 in progress. No milestone has passed its full acceptance gate.**

## Implemented

- Initial architecture, threat model, benchmark, research, QC, reward, mutation, UI and acceptance specifications.
- VG001 FastAPI and SQLAlchemy task source, seeded fixtures, privately derived workloads, and an independent functional and integrity grader.
- Constrained Docker SDK path for one scripted VG001 reference profile. The path collects real PostgreSQL statement counts, captures source and protected-row evidence, exercises fixed instances of all four tools, and removes containers by run labels.
- FastAPI researcher authentication, project access checks, task and instance requests, idempotent run admission, ordered event retrieval and SSE, and authorized evidence and artifact access.
- Alembic schema, database run-state constraints, an append-only event store, PostgreSQL job recovery and Redis notifications, filesystem artifact hashing, and the reference run worker.
- Reward gating, QC disposition rules, CLI, development Compose configuration, and local component tests.

The scripted reference profile is the only executable profile implemented. Its broker returns a batch of tool evidence. The runner is designed to fail closed if effective Docker isolation checks cannot be established. Successful reference execution and cleanup have yet to be observed.

## Observed results

| Check | Result |
| --- | --- |
| Initial repository inspection | The supplied Windows directory was empty and outside a Git checkout. |
| PowerShell toolchain inspection | Node v25.9.0, npm 11.12.1 and uv were available. PostgreSQL 17.4 and Redis 3.0.504 executables were present. |
| Python component tests via the pgAdmin Python 3.13.2 runtime | 19 passed. These are isolated tests of seeds, grading, reward, state transitions, archive handling and daemon policy. |
| Python 3.12 grammar check via `ast.parse(feature_version=(3, 12))` | All checked Python sources parsed. |
| Alembic offline `upgrade head --sql` | PostgreSQL DDL rendered. Schema execution remains unverified. |
| `uv python install 3.12` | Blocked by Windows socket error 10013 during the download. The installed managed Python 3.12 executable also returned access denied. |
| `uv sync --offline --all-groups` | Failed because no accessible Python 3.12 interpreter was found. |
| `npm.cmd view react version --fetch-retries=0 --fetch-timeout=5000` | Blocked by registry connection EACCES. |
| Disposable PostgreSQL `initdb` | Blocked by restricted-token and directory errors under this Windows host. No shared database was touched. |
| Docker CLI and daemon, WSL | Docker CLI absent. `wsl.exe --status` returned `Wsl/EnumerateDistros/Service/E_ACCESSDENIED`. |
| Ruff, mypy, full pytest, Docker integration, strict preflight, reference smoke | Blocked by the unavailable verified Python 3.12 dependency set and Linux Docker runtime. |

The hash-chain test requires the pinned dependency set. Developer metadata lists version ranges pending verified lockfile resolution. Production container digests must be resolved on the supported host. No runtime traces, benchmark numbers, screenshots, or model grades were generated from the blocked integration paths.

## Remaining gates

Milestone 1 still needs real PostgreSQL, Redis and Docker integration, dependency lockfiles, an observed reference execution, and general tool brokerage with authoritative per-step evidence. Milestones 2–5 still need the remaining catalog, snapshot and replay, broader verification and QC, export, the research UI, concurrency results, and campaigns. External paid-model evaluation and deployment are separate, outstanding validation gates.

Use the Linux commands in README.md and docs/ACCEPTANCE_TESTS.md to reproduce outstanding checks.
