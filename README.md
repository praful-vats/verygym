# VeriGym

VeriGym is a self-hosted research platform for seeded backend-engineering benchmarks. It records what an agent did and traces its reward to independent observations of application behavior and protected state.

The development build implements the VG001 scripted reference path. See [BUILD_STATUS.md](BUILD_STATUS.md) for the checks actually run and the remaining release gates.

## Supported runtime

Use a dedicated Linux Docker test host with cgroup v2, effective CPU, memory and PID controls, and an enforcing AppArmor profile. Install Docker Compose, Python 3.12 and uv. The broker runs an active preflight before accepting work.

Supply verified repository digest references for a Python 3.12 Debian slim base, PostgreSQL 17 Debian image, and Redis 7. Confirm those images are available locally. Build the candidate image on the runner daemon with the approved Python reference.

```sh
docker build --build-arg PYTHON_IMAGE="$VERIGYM_PYTHON_IMAGE" \
  -f infra/docker/candidate.Dockerfile -t verigym/candidate:dev .
docker image inspect verigym/candidate:dev --format '{{.Id}}'
```

Copy `.env.example` to `.env` and supply the returned candidate image ID, parent image references and fresh local service secrets. The broker uses the daemon socket configured in that file. Start the stack and create a research account.

```sh
docker compose up -d --build
docker compose exec worker verigym doctor --strict
docker compose exec api verigym db bootstrap researcher@example.test
```

Install local dependencies with `uv sync --all-groups`. Use the returned project UUID and a token from `uv run verigym login researcher@example.test` as `VERIGYM_PROJECT_ID` and `VERIGYM_API_TOKEN`. Run `uv run python scripts/smoke.py` to exercise the real reference workflow. The API is bound to loopback at port 8400.

The [architecture](docs/ARCHITECTURE.md) and [acceptance tests](docs/ACCEPTANCE_TESTS.md) describe the larger build.
