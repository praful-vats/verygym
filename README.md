# VeriGym

VeriGym is a self-hosted research platform for seeded backend-engineering benchmarks. It records what an agent did and traces its reward to independent observations of application behavior and protected state.

The development build runs the scripted VG001 PostgreSQL query-amplification benchmark. The [build ledger](BUILD_STATUS.md) records validation results and remaining acceptance gates.

| Service | Address |
| --- | --- |
| EC2 API | [https://54.66.27.199.sslip.io](https://54.66.27.199.sslip.io) |
| OpenAPI documentation | [Swagger UI](https://54.66.27.199.sslip.io/docs) |
| GitHub Pages researcher console | [https://praful-vats.github.io/verygym/](https://praful-vats.github.io/verygym/) |

## Researcher console

Open the console and sign in with a researcher account or enter a bearer token. The console saves the token for the current browser tab and backend origin. You can change the backend URL in **Connection**. Select a project, choose **VG001**, and enter a seed to launch the scripted reference run. Select a recent run to review its functional outcome, integrity result, QC disposition, reward, and trace root hash.

The console requests a seeded instance with `POST /api/v1/tasks/VG001/instances` and queues it with `POST /api/v1/runs?project_id=…`. It reads authorized run events over SSE and can recover them through the paginated events endpoint. The scripted worker commits its tool evidence in a batch, so several events can arrive together.

## Deploy to a fresh Ubuntu EC2 host

1. Attach an Elastic IP to a dedicated Ubuntu EC2 host. Allow inbound TCP 80 and 443 and restrict SSH to the administrator's source address. Install Docker Engine with the Compose plugin. The runner checks cgroup v2 and AppArmor enforcement at startup. [Docker installation for Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
2. Clone the repository and resolve the image digests. Replace the example Elastic IP with the address attached to your host.

   ```sh
   git clone https://github.com/praful-vats/verygym.git
   cd verygym
   ELASTIC_IP=54.66.27.199

   (
     set -eu
     test ! -e .env || { printf '%s\n' 'Use the existing .env for an upgrade.' >&2; exit 1; }
     umask 077
     docker pull python:3.12-slim-bookworm
     docker pull postgres:17-bookworm
     docker pull redis:7-bookworm
     docker pull caddy:2-alpine

     image_digest() { docker image inspect "$1" --format '{{index .RepoDigests 0}}'; }
     python_image=$(image_digest python:3.12-slim-bookworm)
     postgres_image=$(image_digest postgres:17-bookworm)
     redis_image=$(image_digest redis:7-bookworm)
     caddy_image=$(image_digest caddy:2-alpine)
     docker build --build-arg PYTHON_IMAGE="$python_image" \
       -f infra/docker/candidate.Dockerfile -t verigym/candidate:dev .
     candidate_image=$(docker image inspect verigym/candidate:dev --format '{{.Id}}')

     cat > .env <<EOF
   VERIGYM_PYTHON_IMAGE=$python_image
   VERIGYM_POSTGRES_IMAGE=$postgres_image
   VERIGYM_REDIS_IMAGE=$redis_image
   VERIGYM_CADDY_IMAGE=$caddy_image
   VERIGYM_CANDIDATE_IMAGE=$candidate_image
   VERIGYM_PUBLIC_HOST=$ELASTIC_IP.sslip.io
   VERIGYM_FRONTEND_ORIGIN=https://praful-vats.github.io
   VERIGYM_RUNNER_SCOPE=verigym-$(openssl rand -hex 8)
   VERIGYM_DB_PASSWORD=$(openssl rand -hex 32)
   VERIGYM_BROKER_TOKEN=$(openssl rand -hex 32)
   VERIGYM_CATALOG_TOKEN=$(openssl rand -hex 32)
   VERIGYM_CHALLENGE_KEY=$(openssl rand -hex 32)
   EOF
   )
   ```

3. Start the service, wait for health checks, and bootstrap the researcher. Set the password when prompted and record the returned project UUID.

   ```sh
   docker compose --profile https up -d --build
   docker compose --profile https ps
   docker compose exec worker verigym doctor --strict
   docker compose exec api verigym db bootstrap researcher@example.test
   curl --fail --show-error "https://$ELASTIC_IP.sslip.io/health/ready"
   ```

   The `https` profile runs Caddy with persistent certificate storage. Caddy proxies to the API over an internal network and permits API requests from the configured frontend origin. For a loopback-only deployment, omit `--profile https`. The API's native published port is `127.0.0.1:8400`.

4. Install uv with Python 3.12 available, then verify the browser preflight and run the benchmark smoke test. The preflight should return HTTP 204 with the frontend origin and allow `Last-Event-ID`.

   ```sh
   curl -i -X OPTIONS "https://$ELASTIC_IP.sslip.io/api/v1/runs" \
     -H 'Origin: https://praful-vats.github.io' \
     -H 'Access-Control-Request-Method: GET' \
     -H 'Access-Control-Request-Headers: authorization,last-event-id'
   uv sync --all-groups
   export VERIGYM_API_URL="https://$ELASTIC_IP.sslip.io"
   export VERIGYM_PROJECT_ID='<project UUID from bootstrap>'
   VERIGYM_API_TOKEN=$(uv run verigym login researcher@example.test)
   export VERIGYM_API_TOKEN
   uv run python scripts/smoke.py
   unset VERIGYM_API_TOKEN
   ```

### Update the existing EC2 deployment

On the existing host, save the two manual source overrides before pulling. Keep your deployed `.env`, data volumes, and candidate image ID.

```sh
cd ~/verygym
git status --short
git stash push -m 'Back up EC2 runtime overrides' -- \
  infra/docker/control.Dockerfile orchestrator/sandbox/docker_runner.py
git pull --ff-only
```

The integrated fixes replace those overrides, so keep the stash as a backup. Published task versions bind to an immutable image, so replacing the existing candidate image ID requires a task version change. Add `VERIGYM_PUBLIC_HOST` and `VERIGYM_FRONTEND_ORIGIN` to that `.env`. After the current reference run finishes, stop the manual `verigym-caddy` container to free ports 80 and 443, then run `docker compose --profile https up -d --build`. Rerun strict preflight, the HTTPS health check, and the smoke test.

The control build installs `greenlet` from `pyproject.toml` for SQLAlchemy async I/O. On Docker Engine 29, the broker transfers bounded workspace files through `exec_run` and writes atomically on the writable `/workspace` tmpfs while keeping the container root read-only.

## Publish the static console

In the GitHub repository, open **Settings → Pages** and choose **GitHub Actions** as the publishing source. Push the changes to `main` or run **Deploy researcher console** from the Actions tab. The workflow tests the JavaScript and publishes `frontend/` as the Pages artifact. [GitHub Pages publishing sources](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

For local browser development, serve `frontend/` with `python -m http.server 8080 --directory frontend` and set the development proxy's `VERIGYM_FRONTEND_ORIGIN` to `http://localhost:8080` if testing against a separate backend origin.

See the [architecture](docs/ARCHITECTURE.md), [threat model](docs/THREAT_MODEL.md), and [acceptance tests](docs/ACCEPTANCE_TESTS.md) for service boundaries and validation requirements.
