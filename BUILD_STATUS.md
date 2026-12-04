# VeriGym build status

**Milestone 1 in progress. No milestone has passed its full acceptance gate.**

## Implemented

- Initial architecture, threat model, benchmark, research, QC, reward, mutation, UI and acceptance specifications.
- VG001 FastAPI and SQLAlchemy task source, seeded fixtures, privately derived workloads, and an independent functional and integrity grader.
- Constrained Docker SDK path for one scripted VG001 reference profile. The path collects real PostgreSQL statement counts, captures source and protected-row evidence, exercises fixed instances of all four tools, and removes containers by run labels.
- FastAPI researcher authentication, project access checks, task and instance requests, idempotent run admission, ordered event retrieval and SSE, and authorized evidence and artifact access.
- Alembic schema, database run-state constraints, an append-only event store, PostgreSQL job recovery and Redis notifications, filesystem artifact hashing, and the reference run worker.
- Reward gating, QC disposition rules, CLI, development Compose configuration, and local component tests.

The scripted VG001 reference profile is the executable benchmark in this build. The broker returns tool evidence in a batch. The runner requires its configured Docker isolation preflight to pass.

## EC2 and Pages

- The operator reported strict preflight with `validated: true`, researcher bootstrap, and a successful `scripts/smoke.py` VG001 reference run on the Ubuntu EC2 deployment. The [API](https://54.66.27.199.sslip.io) and its [Swagger UI](https://54.66.27.199.sslip.io/docs) use HTTPS through Caddy.
- The repository now declares `greenlet` for SQLAlchemy async operations and uses bounded base64 `exec_run` transfers to the writable `/workspace` tmpfs with a read-only container root. These changes capture the runtime fixes used on EC2.
- The optional Compose `https` profile declares Caddy, certificate volumes, and CORS for the GitHub Pages origin. Switching the existing host from the manual proxy to this profile requires a deployment and a smoke test.
- The static researcher console and Pages workflow target [https://praful-vats.github.io/verygym/](https://praful-vats.github.io/verygym/). Pages publication requires the GitHub Actions publishing source and a successful workflow run.

## Deployment verification

[GitHub Actions run 1](https://github.com/praful-vats/verygym/actions/runs/47280368976) verified the repository changes on Ubuntu.

| Check | Result |
| --- | --- |
| `python -m pytest tests/unit tests/security -q` (Python 3.12) | 25 passed, 8 subtests passed. |
| `node --test tests/frontend/*.test.mjs` | 5 passed. |
| `caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile` | Valid configuration. |
| GitHub Pages deploy | `configure-pages` returned HTTP 404 because Pages was disabled. Enable the GitHub Actions source in repository Pages settings and rerun deployment. |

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

Milestone 1 still needs a full integration suite, dependency lockfiles, and general tool brokerage with authoritative per-step evidence. Milestones 2-5 still need the remaining catalog, snapshot and replay, broader verification and QC, export, concurrency results, and campaigns. External paid-model evaluation remains outstanding.

Use the Linux commands in README.md and docs/ACCEPTANCE_TESTS.md to reproduce outstanding checks.
