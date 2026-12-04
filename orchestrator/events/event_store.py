from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from orchestrator.events.hash_chain import GENESIS, canonical_json, seal_event


async def append_event(
    connection: AsyncConnection,
    run_id: UUID,
    kind: str,
    actor: str,
    payload: dict[str, Any],
    *,
    step_index: int | None = None,
    artifact_refs: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    """Serialize event append operations on the run row within the caller's transaction."""
    run = await connection.execute(text("SELECT id FROM runs WHERE id=:run FOR UPDATE"), {"run": run_id})
    run.scalar_one()
    last = (await connection.execute(text(
        "SELECT sequence,event_hash FROM trace_events WHERE run_id=:run ORDER BY sequence DESC LIMIT 1"
    ), {"run": run_id})).one_or_none()
    sequence = 0 if last is None else last.sequence + 1
    occurred_at = datetime.now(UTC).isoformat()
    event_id = uuid4()
    event = seal_event({
        "schema_version": "1.0",
        "event_id": str(event_id),
        "run_id": str(run_id),
        "sequence": sequence,
        "step_index": step_index,
        "event_type": kind,
        "actor": actor,
        "logical_tick": sequence,
        "occurred_at": occurred_at,
        "payload": payload,
        "artifact_refs": list(artifact_refs),
        "previous_event_hash": GENESIS if last is None else last.event_hash,
    })
    await connection.execute(text("""
        INSERT INTO trace_events (
            run_id, sequence, event_id, step_index, event_type, actor, logical_tick, payload,
            envelope, previous_event_hash, event_hash, occurred_at
        ) VALUES (
            :run_id, :sequence, :event_id, :step_index, :event_type, :actor, :logical_tick,
            CAST(:payload AS jsonb), CAST(:envelope AS jsonb), :previous_event_hash,
            :event_hash, CAST(:occurred_at AS timestamptz)
        )
    """), {**event, "payload": canonical_json(payload).decode(), "envelope": canonical_json(event).decode()})
    await enqueue(connection, "run_event", {"run_id": str(run_id), "sequence": sequence})
    return event


async def enqueue(connection: AsyncConnection, topic: str, payload: dict[str, Any]) -> None:
    await connection.execute(text("""
        INSERT INTO outbox_events (id,topic,payload) VALUES (:id,:topic,CAST(:payload AS jsonb))
    """), {"id": uuid4(), "topic": topic, "payload": canonical_json(payload).decode()})
