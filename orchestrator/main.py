from asyncio import sleep
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import Field, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection
from starlette.exceptions import HTTPException as StarletteHTTPException

from contracts.common import Seed, StrictModel
from contracts.runs import CreateRunRequest, ModelConfig
from orchestrator.api.auth import auth_token, login, project_role
from orchestrator.artifacts.filesystem import ArtifactStore
from orchestrator.config import Settings
from orchestrator.db.session import build_engine
from orchestrator.events.hash_chain import canonical_hash, canonical_json
from orchestrator.services.run_service import PUBLIC_RUN_SQL, ConflictError, create_run, transition
from orchestrator.services.state_machine import TERMINAL_STATUSES, RunStatus
from tasks.catalog.VG001_n_plus_one.fixtures import INSTRUCTIONS, MUTATION_VERSION, TASK_ID, TASK_VERSION
from tasks.registry import TITLE, vg001_manifest

ROOT = "/api/v1"
REQUESTS = Counter("verigym_http_requests_total", "Completed HTTP requests", ["method", "status"])


class Login(StrictModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=512)


class ProjectCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)


class InstanceCreate(StrictModel):
    seed: Seed


@asynccontextmanager
async def lifespan(api: FastAPI) -> AsyncIterator[None]:
    settings = Settings.load()
    api.state.settings = settings
    api.state.engine = build_engine()
    api.state.redis = Redis.from_url(settings.redis_url, socket_connect_timeout=3,
                                     socket_timeout=5, max_connections=32)
    api.state.artifacts = ArtifactStore(settings.artifact_directory)
    try:
        yield
    finally:
        await api.state.redis.aclose()
        await api.state.engine.dispose()


app = FastAPI(title="VeriGym", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def request_tracking(request: Request, call_next: Any) -> Response:
    request.state.request_id = str(uuid4())
    response: Response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    REQUESTS.labels(request.method, str(response.status_code)).inc()
    return response


def error(request: Request, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {
        "code": code, "message": message, "request_id": request.state.request_id,
    }})


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    codes = {400: "BAD_REQUEST", 401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND",
             409: "RUN_CONFLICT", 422: "INVALID_INPUT", 429: "RATE_LIMITED", 503: "SERVICE_UNAVAILABLE"}
    return error(request, exc.status_code, codes.get(exc.status_code, "REQUEST_FAILED"), str(exc.detail))


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error(request, 422, "INVALID_INPUT", "Request does not match the endpoint schema")


async def connection() -> AsyncIterator[AsyncConnection]:
    async with app.state.engine.begin() as conn:
        yield conn


Database = Annotated[AsyncConnection, Depends(connection, scope="function")]


async def user_id(db: Database, authorization: Annotated[str | None, Header()] = None) -> UUID:
    if authorization is not None and authorization.startswith("Bearer "):
        user = await auth_token(db, authorization[7:])
        if user is not None:
            return user
    raise HTTPException(401, "A valid bearer token is required")


User = Annotated[UUID, Depends(user_id, scope="function")]


async def require_project(db: AsyncConnection, user: UUID, project: UUID, *, write: bool = False) -> None:
    role = await project_role(db, user, project)
    if role is None:
        raise HTTPException(404, "Project not found")
    if write and role == "viewer":
        raise HTTPException(403, "Project role does not permit changes")


async def require_run(db: AsyncConnection, user: UUID, run_id: UUID) -> dict[str, Any]:
    row = (await db.execute(text(f"""
        SELECT {PUBLIC_RUN_SQL} FROM runs WHERE id=:run AND EXISTS (
            SELECT 1 FROM project_members m WHERE m.project_id=runs.project_id AND m.user_id=:user
        )
    """), {"run": run_id, "user": user})).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Run not found")
    return dict(row)


@app.get("/health/live")
async def live() -> dict[str, bool]:
    return {"ok": True}


@app.get("/health/ready")
async def ready() -> dict[str, bool]:
    try:
        async with app.state.engine.connect() as db:
            await db.execute(text("SELECT id FROM runs LIMIT 0"))
        await app.state.redis.ping()
    except Exception as exc:
        raise HTTPException(503, "PostgreSQL or Redis unavailable") from exc
    return {"ok": True}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post(f"{ROOT}/auth/login")
async def create_token(body: Login, request: Request, db: Database) -> dict[str, str]:
    address = request.client.host if request.client is not None else "unknown"
    try:
        attempts = await app.state.redis.eval(
            "local n=redis.call('INCR',KEYS[1]); if n == 1 then redis.call('EXPIRE',KEYS[1],60) end; return n",
            1, f"verigym:login:{address}",
        )
    except RedisError as exc:
        raise HTTPException(503, "Rate limiter unavailable") from exc
    if attempts > 15:
        raise HTTPException(429, "Login rate limit exceeded")
    result = await login(db, body.email, body.password)
    if result is None:
        raise HTTPException(401, "Invalid email or password")
    token_id, token = result
    return {"token_id": str(token_id), "access_token": token, "token_type": "bearer"}


@app.delete(f"{ROOT}/auth/tokens/{{token_id}}", status_code=204)
async def delete_token(token_id: UUID, user: User, db: Database) -> Response:
    await db.execute(text("DELETE FROM auth_tokens WHERE id=:id AND user_id=:user"),
                     {"id": token_id, "user": user})
    return Response(status_code=204)


@app.get(f"{ROOT}/projects")
async def list_projects(user: User, db: Database) -> list[dict[str, Any]]:
    rows = await db.execute(text("""
        SELECT p.id,p.name,m.role FROM projects p JOIN project_members m ON m.project_id=p.id
        WHERE m.user_id=:user ORDER BY p.created_at DESC LIMIT 100
    """), {"user": user})
    return [dict(row) for row in rows.mappings()]


@app.post(f"{ROOT}/projects", status_code=201)
async def add_project(body: ProjectCreate, user: User, db: Database) -> dict[str, str]:
    project = uuid4()
    await db.execute(text("INSERT INTO projects (id,name,owner_id) VALUES (:id,:name,:user)"),
                     {"id": project, "name": body.name, "user": user})
    await db.execute(text("INSERT INTO project_members VALUES (:project,:user,'owner')"),
                     {"project": project, "user": user})
    return {"id": str(project), "name": body.name, "role": "owner"}


@app.get(f"{ROOT}/tasks")
async def tasks(user: User, db: Database) -> list[dict[str, Any]]:
    results = (await db.execute(text("SELECT manifest FROM tasks ORDER BY task_id,version"))).scalars()
    return list(results)


@app.get(f"{ROOT}/tasks/{{task_id}}")
async def get_task(task_id: str, user: User, db: Database) -> dict[str, Any]:
    value = (await db.execute(text("""
        SELECT manifest FROM tasks WHERE task_id=:id ORDER BY created_at DESC LIMIT 1
    """), {"id": task_id})).scalar_one_or_none()
    if value is None:
        raise HTTPException(404, "Published task not found")
    return dict(value)


@app.get(f"{ROOT}/tasks/{{task_id}}/versions/{{version}}")
async def get_task_version(task_id: str, version: str, user: User, db: Database) -> dict[str, Any]:
    value = (await db.execute(text(
        "SELECT manifest FROM tasks WHERE task_id=:id AND version=:version"
    ), {"id": task_id, "version": version})).scalar_one_or_none()
    if value is None:
        raise HTTPException(404, "Published task version not found")
    return dict(value)


@app.post(f"{ROOT}/tasks/{{task_id}}/instances", status_code=201)
async def add_instance(task_id: str, body: InstanceCreate, user: User) -> dict[str, Any]:
    if task_id != TASK_ID:
        raise HTTPException(404, "Executable task not found")
    settings: Settings = app.state.settings
    try:
        async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
            response = await client.get(f"{settings.broker_url}/vg001/instances",
                                        params={"seed": body.seed},
                                        headers={"Authorization": f"Bearer {settings.catalog_token}"})
            response.raise_for_status()
            generated = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Seeded environment unavailable") from exc
    identity = UUID(generated["id"])
    manifest = vg001_manifest(generated["candidate_image"]).model_dump(mode="json")
    fingerprint = canonical_hash(manifest)
    public = {"order_count": generated["order_count"]}
    async with app.state.engine.begin() as db:
        await db.execute(text("""
            INSERT INTO tasks(task_id,version,title,difficulty,manifest,manifest_hash)
            VALUES(:task,:version,:title,'medium',CAST(:manifest AS jsonb),:hash)
            ON CONFLICT DO NOTHING
        """), {"task": TASK_ID, "version": TASK_VERSION, "title": TITLE,
                "manifest": canonical_json(manifest).decode(), "hash": fingerprint})
        published = (await db.execute(text(
            "SELECT manifest_hash FROM tasks WHERE task_id=:task AND version=:version"
        ), {"task": TASK_ID, "version": TASK_VERSION})).scalar_one()
        if published != fingerprint:
            raise HTTPException(409, "Published task image changed without a task version change")
        await db.execute(text("""
            INSERT INTO task_instances (
                id,task_id,task_version,seed,split,mutation_version,public_parameters,public_instruction,
                environment_digest,initial_state_digest,private_manifest_commitment
            ) VALUES (
                :id,:task,:version,:seed,'train',:mutation,CAST(:public AS jsonb),:instruction,
                :environment,:initial,:commitment
            ) ON CONFLICT DO NOTHING
        """), {"id": identity, "task": TASK_ID, "version": TASK_VERSION, "seed": body.seed,
                "mutation": MUTATION_VERSION, "public": canonical_json(public).decode(),
                "instruction": INSTRUCTIONS, "environment": generated["environment_digest"],
                "initial": generated["initial_state_digest"], "commitment": generated["private_manifest_commitment"]})
        row = (await db.execute(text(
            "SELECT environment_digest,initial_state_digest,private_manifest_commitment FROM task_instances WHERE id=:id"
        ), {"id": identity})).one()
        if tuple(row) != (generated["environment_digest"], generated["initial_state_digest"],
                          generated["private_manifest_commitment"]):
            raise HTTPException(409, "Existing instance is bound to a different immutable environment")
    return {"instance_id": str(identity), "task_id": TASK_ID, "seed": str(body.seed), "split": "train",
            "public_parameters": public, "public_instruction": INSTRUCTIONS, "initial_state_digest": row[1]}


@app.get(f"{ROOT}/instances/{{instance_id}}")
async def get_instance(instance_id: UUID, user: User, db: Database) -> dict[str, Any]:
    row = (await db.execute(text("""
        SELECT id AS instance_id,task_id,task_version,CAST(seed AS text) AS seed,split,public_instruction,
            public_parameters,mutation_version,environment_digest,initial_state_digest,private_manifest_commitment
        FROM task_instances WHERE id=:id
    """), {"id": instance_id})).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Instance not found")
    return dict(row)


@app.post(f"{ROOT}/runs", status_code=202)
async def enqueue_run(project_id: UUID, request: Request, user: User, db: Database) -> dict[str, Any]:
    await require_project(db, user, project_id, write=True)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 8192:
            raise HTTPException(422, "Run request is too large")
    try:
        data = CreateRunRequest.model_validate_json(bytes(body))
    except ValidationError as exc:
        raise HTTPException(422, "Invalid run request") from exc
    if data.model != ModelConfig(provider="reference", model_id="vg001-selectin-v1") or data.campaign_id is not None:
        raise HTTPException(422, "This build accepts the VG001 reference profile")
    instance = (await db.execute(text("SELECT task_id FROM task_instances WHERE id=:id"),
                                 {"id": data.instance_id})).scalar_one_or_none()
    if instance != TASK_ID:
        raise HTTPException(404, "Executable instance not found")
    try:
        return await create_run(db, project_id, data)
    except ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get(f"{ROOT}/runs")
async def list_runs(
    project_id: UUID, user: User, db: Database, before: UUID | None = None,
    limit: int = Query(25, ge=1, le=100),
) -> list[dict[str, Any]]:
    await require_project(db, user, project_id)
    rows = (await db.execute(text(f"""
        SELECT {PUBLIC_RUN_SQL} FROM runs
        WHERE project_id=:project AND (
            CAST(:before AS uuid) IS NULL OR (created_at,id) < (
                SELECT created_at,id FROM runs WHERE id=:before AND project_id=:project
            )
        )
        ORDER BY created_at DESC, id DESC LIMIT :limit
    """), {"project": project_id, "before": before, "limit": limit})).mappings()
    return [dict(row) for row in rows]


@app.get(f"{ROOT}/runs/{{run_id}}")
async def get_run(run_id: UUID, user: User, db: Database) -> dict[str, Any]:
    return await require_run(db, user, run_id)


@app.post(f"{ROOT}/runs/{{run_id}}/cancel", status_code=202)
async def cancel(run_id: UUID, user: User, db: Database) -> dict[str, str]:
    row = await require_run(db, user, run_id)
    await require_project(db, user, row["project_id"], write=True)
    try:
        await transition(db, run_id, RunStatus(row["status"]), RunStatus.CANCELLED, row["status_version"])
    except (ValueError, ConflictError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": "cancelled"}


@app.get(f"{ROOT}/runs/{{run_id}}/events")
async def list_events(
    run_id: UUID, user: User, db: Database, after: int = Query(-1, ge=-1), limit: int = Query(100, ge=1, le=100),
) -> list[dict[str, Any]]:
    await require_run(db, user, run_id)
    return await read_events(db, run_id, after, limit)


async def read_events(db: AsyncConnection, run_id: UUID, after: int, limit: int) -> list[dict[str, Any]]:
    rows = (await db.execute(text("""
        SELECT envelope FROM trace_events WHERE run_id=:run AND sequence>:after ORDER BY sequence LIMIT :limit
    """), {"run": run_id, "after": after, "limit": limit})).scalars()
    return list(rows)


@app.get(f"{ROOT}/runs/{{run_id}}/stream")
async def stream_events(
    run_id: UUID, request: Request, user: User, db: Database,
    last_event_id: Annotated[int, Header(ge=-1)] = -1,
) -> StreamingResponse:
    await require_run(db, user, run_id)

    async def stream() -> AsyncIterator[bytes]:
        cursor = last_event_id
        while not await request.is_disconnected():
            async with app.state.engine.connect() as connection:
                run = await require_run(connection, user, run_id)
                events = await read_events(connection, run_id, cursor, 100)
            for event in events:
                cursor = event["sequence"]
                yield f"id: {cursor}\ndata: ".encode() + canonical_json(event) + b"\n\n"
            if len(events) < 100:
                if RunStatus(run["status"]) in TERMINAL_STATUSES and run["cleanup_status"] in {
                    "complete", "cleanup_failed",
                }:
                    return
                yield b": waiting\n\n"
                try:
                    await app.state.redis.xread({"verigym:run_event": "$"}, count=1, block=1200)
                except RedisError:
                    await sleep(1.2)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    })


@app.get(f"{ROOT}/runs/{{run_id}}/verification")
async def get_verification(run_id: UUID, user: User, db: Database) -> dict[str, Any]:
    await require_run(db, user, run_id)
    result = (await db.execute(text("""
        SELECT verifier_version,rubric_version,final_state_hash,result_hash,functional_score,
               mandatory_checks_passed,integrity_outcome,checks,evidence
        FROM verification_results WHERE run_id=:run ORDER BY created_at DESC LIMIT 1
    """), {"run": run_id})).mappings().one_or_none()
    if result is None:
        raise HTTPException(404, "Verification evidence has not been committed")
    return dict(result)


@app.get(f"{ROOT}/runs/{{run_id}}/qc")
async def get_qc(run_id: UUID, user: User, db: Database) -> dict[str, Any]:
    await require_run(db, user, run_id)
    result = (await db.execute(text("""
        SELECT policy_version,trace_root_hash,risk_score,readiness_score,disposition,training_eligible,
               failure_labels,report_hash
        FROM qc_reports WHERE run_id=:run ORDER BY created_at DESC LIMIT 1
    """), {"run": run_id})).mappings().one_or_none()
    if result is None:
        raise HTTPException(404, "QC evidence has not been committed")
    return dict(result)


@app.get(f"{ROOT}/runs/{{run_id}}/reward")
async def get_reward(run_id: UUID, user: User, db: Database) -> dict[str, Any]:
    await require_run(db, user, run_id)
    result = (await db.execute(text("""
        SELECT verification_id,qc_report_id,reward_version,reward,eligible_for_rl,breakdown
        FROM reward_records WHERE run_id=:run ORDER BY created_at DESC LIMIT 1
    """), {"run": run_id})).mappings().one_or_none()
    if result is None:
        raise HTTPException(404, "Reward evidence has not been committed")
    return dict(result)


@app.get(f"{ROOT}/artifacts/{{digest}}")
async def artifact(digest: str, user: User, db: Database) -> FileResponse:
    result = (await db.execute(text("""
        SELECT a.media_type FROM artifacts a WHERE a.sha256=:digest AND EXISTS (
            SELECT 1 FROM run_artifacts ra JOIN runs r ON r.id=ra.run_id
            JOIN project_members m ON m.project_id=r.project_id
            WHERE ra.artifact_sha256=a.sha256 AND m.user_id=:user
        )
    """), {"digest": digest, "user": user})).scalar_one_or_none()
    if result is None:
        raise HTTPException(404, "Artifact not found")
    try:
        file = app.state.artifacts.verified_path(digest)
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Artifact integrity verification failed") from exc
    return FileResponse(file, media_type="application/octet-stream", filename=digest,
                        headers={"X-Content-Type-Options": "nosniff"})
