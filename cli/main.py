import asyncio
import json
import os
from typing import Any
from uuid import UUID, uuid4

import httpx
import typer
from sqlalchemy import text

from orchestrator.api.auth import hasher
from orchestrator.db.session import build_engine
from orchestrator.events.hash_chain import canonical_hash, canonical_json
from tasks.catalog.VG001_n_plus_one.fixtures import TASK_ID, TASK_VERSION
from tasks.registry import TITLE, vg001_manifest

app = typer.Typer(no_args_is_help=True)
db_app = typer.Typer(no_args_is_help=True)
runs_app = typer.Typer(no_args_is_help=True)
app.add_typer(db_app, name="db")
app.add_typer(runs_app, name="runs")


def output(data: Any) -> None:
    typer.echo(json.dumps(data, indent=2, ensure_ascii=False))


def api(method: str, path: str, **kwargs: Any) -> Any:
    url = os.environ.get("VERIGYM_API_URL", "http://127.0.0.1:8400").rstrip("/")
    token = os.environ.get("VERIGYM_API_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with httpx.Client(timeout=15, trust_env=False, headers=headers) as client:
            response = client.request(method, f"{url}/api/v1{path}", **kwargs)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        typer.echo(f"HTTP {exc.response.status_code} {exc.response.text}", err=True)
        raise typer.Exit(1) from exc
    except httpx.HTTPError as exc:
        typer.echo(f"API connection failed: {type(exc).__name__}", err=True)
        raise typer.Exit(1) from exc


@app.command()
def doctor(strict: bool = typer.Option(False, "--strict")) -> None:
    """Inspect the running broker's effective Linux isolation preflight."""
    url = os.environ.get("VERIGYM_DOCTOR_URL", os.environ.get("VERIGYM_BROKER_URL"))
    token = os.environ.get("VERIGYM_BROKER_TOKEN")
    if not (url and token):
        typer.echo("Configure the internal broker URL and operator token from a trusted service network", err=True)
        raise typer.Exit(1 if strict else 0)
    try:
        response = httpx.get(f"{url.rstrip('/')}/doctor", headers={"Authorization": f"Bearer {token}"},
                             timeout=8, trust_env=False)
        response.raise_for_status()
        output({"validated": True, "isolation": response.json()})
    except httpx.HTTPError as exc:
        typer.echo(f"Broker preflight unavailable: {type(exc).__name__}", err=True)
        raise typer.Exit(1 if strict else 0) from exc


@db_app.command("bootstrap")
def bootstrap(email: str, project: str = "VeriGym Research") -> None:
    """Create a researcher and publish the configured VG001 runtime identity."""
    email = email.strip().lower()
    if "@" not in email or not 3 <= len(email) <= 254:
        raise typer.BadParameter("valid email required")
    password = typer.prompt("Researcher password", hide_input=True, confirmation_prompt=True)
    if len(password) < 12:
        raise typer.BadParameter("use at least 12 characters")
    digest = hasher.hash(password)

    async def create() -> None:
        image = os.environ["VERIGYM_CANDIDATE_IMAGE"]
        manifest = vg001_manifest(image).model_dump(mode="json")
        engine = build_engine()
        user, project_id = uuid4(), uuid4()
        try:
            async with engine.begin() as db:
                await db.execute(text("INSERT INTO users (id,email,password_hash) VALUES (:id,:email,:hash)"),
                                 {"id": user, "email": email, "hash": digest})
                await db.execute(text("INSERT INTO projects (id,name,owner_id) VALUES (:id,:name,:owner)"),
                                 {"id": project_id, "name": project, "owner": user})
                await db.execute(text("INSERT INTO project_members VALUES (:project,:user,'owner')"),
                                 {"project": project_id, "user": user})
                await db.execute(text("""
                    INSERT INTO tasks (task_id,version,title,difficulty,manifest,manifest_hash)
                    VALUES (:id,:version,:title,'medium',CAST(:manifest AS jsonb),:hash) ON CONFLICT DO NOTHING
                """), {"id": TASK_ID, "version": TASK_VERSION, "title": TITLE,
                        "manifest": canonical_json(manifest).decode(), "hash": canonical_hash(manifest)})
            output({"project_id": str(project_id), "email": email})
        finally:
            await engine.dispose()

    asyncio.run(create())


@app.command()
def login(email: str) -> None:
    """Return the researcher token for use in the current shell."""
    password = typer.prompt("Password", hide_input=True, err=True)
    result = api("POST", "/auth/login", json={"email": email, "password": password})
    typer.echo(result["access_token"])


@app.command("tasks")
def task_list() -> None:
    output(api("GET", "/tasks"))


@app.command("instance")
def create_instance(task_id: str, seed: int = typer.Option(11, min=0, max=2**63 - 1)) -> None:
    output(api("POST", f"/tasks/{task_id}/instances", json={"seed": seed}))


@runs_app.command("start")
def start_run(project_id: UUID, instance_id: UUID, key: str | None = typer.Option(None)) -> None:
    payload = {"instance_id": str(instance_id), "idempotency_key": key or str(uuid4()),
               "model": {"provider": "reference", "model_id": "vg001-selectin-v1"}}
    output(api("POST", "/runs", params={"project_id": str(project_id)}, json=payload))


@runs_app.command("show")
def show_run(run_id: UUID) -> None:
    output(api("GET", f"/runs/{run_id}"))


@runs_app.command("events")
def show_events(run_id: UUID, after: int = -1) -> None:
    output(api("GET", f"/runs/{run_id}/events", params={"after": after}))


@runs_app.command("cancel")
def cancel_run(run_id: UUID) -> None:
    output(api("POST", f"/runs/{run_id}/cancel"))
