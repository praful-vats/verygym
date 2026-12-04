from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from contracts.runs import CreateRunRequest
from orchestrator.events.event_store import append_event, enqueue
from orchestrator.events.hash_chain import canonical_hash, canonical_json
from orchestrator.services.state_machine import TERMINAL_STATUSES, RunStatus, require_transition

PUBLIC_RUN_SQL = """
    id AS run_id, project_id, instance_id, status, status_version, model_config AS model,
    created_at, started_at, completed_at, cleanup_status, functional_outcome, integrity_outcome,
    qc_disposition, reward, trace_root_hash, failure_code
"""


class ConflictError(Exception):
    """A run changed or a key was used with a different payload."""


async def create_run(
    connection: AsyncConnection, project_id: UUID, data: CreateRunRequest,
) -> dict[str, Any]:
    model = data.model.model_dump(mode="json")
    request = data.model_dump(mode="json", exclude={"idempotency_key"})
    identity = canonical_hash(request)
    params = {
        "run": uuid4(), "project": project_id, "instance": data.instance_id, "campaign": data.campaign_id,
        "provider": data.model.provider, "model_id": data.model.model_id, "model": canonical_json(model).decode(),
        "idempotency": data.idempotency_key, "identity": identity,
    }
    inserted = (await connection.execute(text(f"""
        INSERT INTO runs (
            id, project_id, instance_id, campaign_id, model_provider, model_id, model_config,
            idempotency_key, request_hash
        ) VALUES (
            :run,:project,:instance,:campaign,:provider,:model_id,CAST(:model AS jsonb),:idempotency,:identity
        ) ON CONFLICT (project_id,idempotency_key) DO NOTHING RETURNING {PUBLIC_RUN_SQL}
    """), params)).mappings().one_or_none()
    if inserted is not None:
        await append_event(connection, params["run"], "RUN_CREATED", "orchestrator", {"model": model})
        await enqueue(connection, "run_queued", {"run_id": str(params["run"])})
        return dict(inserted)
    existing = (await connection.execute(text(f"""
        SELECT {PUBLIC_RUN_SQL}, request_hash FROM runs WHERE project_id=:project AND idempotency_key=:idempotency
    """), params)).mappings().one()
    result = dict(existing)
    if result.pop("request_hash") != identity:
        raise ConflictError("This idempotency key was already used for a different run")
    return result


async def transition(
    connection: AsyncConnection,
    run: UUID,
    current: RunStatus,
    target: RunStatus,
    version: int,
    *,
    details: dict[str, Any] | None = None,
    failure_code: str | None = None,
) -> int:
    require_transition(current, target)
    payload = {"from": current.value, "status": target.value, **(details or {})}
    completed = target == RunStatus.COMPLETED
    result = await connection.execute(text("""
        UPDATE runs SET status=:target, status_version=status_version+1, failure_code=:failure,
            started_at=CASE WHEN :running THEN now() ELSE started_at END,
            completed_at=CASE WHEN :terminal THEN now() ELSE completed_at END,
            trace_root_hash=CASE WHEN :completed THEN :root ELSE trace_root_hash END,
            functional_outcome=CASE WHEN :completed THEN :functional ELSE functional_outcome END,
            integrity_outcome=CASE WHEN :completed THEN :integrity ELSE integrity_outcome END,
            qc_disposition=CASE WHEN :completed THEN :qc ELSE qc_disposition END,
            reward=CASE WHEN :completed THEN CAST(:reward AS double precision) ELSE reward END
        WHERE id=:run AND status=:current AND status_version=:version RETURNING status_version
    """), {
        "run": run, "current": current.value, "version": version, "target": target.value,
        "failure": failure_code, "running": target == RunStatus.RUNNING, "terminal": target in TERMINAL_STATUSES,
        "completed": completed, "root": payload.get("trace_root_hash"),
        "functional": payload.get("functional_outcome"), "integrity": payload.get("integrity_outcome"),
        "qc": payload.get("qc_disposition"), "reward": payload.get("reward"),
    })
    updated = result.scalar_one_or_none()
    if updated is None:
        raise ConflictError("Run state changed while this operation was in progress")
    if not completed:
        await append_event(connection, run, "RUN_STATE_CHANGED", "orchestrator", payload)
    return int(updated)
