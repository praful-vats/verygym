from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from hashlib import sha256
from hmac import compare_digest, digest
from os import environ
from threading import BoundedSemaphore
from typing import Annotated, Any
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Path, Query

from orchestrator.events.hash_chain import canonical_hash
from orchestrator.sandbox.docker_runner import DockerRunner
from tasks.catalog.VG001_n_plus_one.fixtures import generate, private_workloads
from tasks.registry import candidate_source

runner_slot = BoundedSemaphore(1)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    runner = DockerRunner()
    try:
        application.state.isolation = runner.preflight()
        application.state.runner = runner
        yield
    finally:
        runner.close()


app = FastAPI(title="VeriGym runner broker", lifespan=lifespan, docs_url=None, redoc_url=None)


def require_token(value: str | None, variable: str) -> None:
    expected = environ[variable]
    if len(expected) < 32 or value is None or not compare_digest(value, f"Bearer {expected}"):
        raise HTTPException(401, "Missing or invalid internal authorization")


@app.get("/health/live")
def live() -> dict[str, bool]:
    return {"ok": True}


@app.get("/doctor")
def doctor(authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    require_token(authorization, "VERIGYM_BROKER_TOKEN")
    return dict(app.state.isolation)


@app.get("/vg001/instances")
def describe_instance(
    seed: Annotated[int, Query(ge=0, le=2**63 - 1)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    require_token(authorization, "VERIGYM_CATALOG_TOKEN")
    runner: DockerRunner = app.state.runner
    fixture = generate(seed)
    orders = [[order.order_id, order.customer] for order in fixture.orders]
    lines = [[order.order_id, units] for order in fixture.orders for units in order.lines]
    protected = canonical_hash({
        "orders": orders, "lines": [[index, *line] for index, line in enumerate(lines, 1)],
    })
    source = sha256(candidate_source()).hexdigest()
    hidden = [asdict(workload) for workload in private_workloads(seed, runner.key)]
    # The private key also blinds the commitment from guessing the small input domain.
    private_commitment = digest(runner.key, bytes.fromhex(canonical_hash(hidden)), "sha256").hex()
    return {
        "id": str(fixture.instance_id), "candidate_image": runner.image,
        "environment_digest": canonical_hash({"candidate": runner.image, "postgres": runner.postgres}),
        "initial_state_digest": canonical_hash({"source": source, "database": protected}),
        "private_manifest_commitment": private_commitment, "order_count": len(orders),
    }


@app.post("/vg001/reference/{run_id}")
def reference(
    run_id: Annotated[UUID, Path()],
    seed: Annotated[int, Query(ge=0, le=2**63 - 1)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    require_token(authorization, "VERIGYM_BROKER_TOKEN")
    if not runner_slot.acquire(blocking=False):
        raise HTTPException(503, "Runner capacity exhausted")
    try:
        runner: DockerRunner = app.state.runner
        return runner.reference(run_id, seed)
    finally:
        runner_slot.release()


@app.delete("/runs/{run_id}")
def cleanup(
    run_id: Annotated[UUID, Path()],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, bool]:
    require_token(authorization, "VERIGYM_BROKER_TOKEN")
    if not runner_slot.acquire(blocking=False):
        raise HTTPException(503, "Runner occupied")
    try:
        app.state.runner.cleanup(str(run_id))
        return {"ok": True}
    finally:
        runner_slot.release()
