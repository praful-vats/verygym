import asyncio
import logging
import os
from dataclasses import asdict
from typing import Any
from uuid import UUID, uuid4, uuid5

import httpx
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from contracts.common import ArtifactRef
from orchestrator.artifacts.filesystem import ArtifactStore
from orchestrator.config import Settings
from orchestrator.db.session import build_engine
from orchestrator.events.event_store import append_event
from orchestrator.events.hash_chain import canonical_hash, canonical_json, validate_chain
from orchestrator.services.run_service import transition
from orchestrator.services.state_machine import TERMINAL_STATUSES, RunStatus
from qc_engine.pipeline import POLICY_VERSION, assess_quality
from qc_engine.scoring.reward import compute_reward
from tasks.registry import RUBRIC_VERSION, VERIFIER_VERSION

log = logging.getLogger(__name__)


def encode(value: Any) -> str:
    return canonical_json(value).decode()


async def claim(engine: AsyncEngine, worker: str) -> dict[str, Any] | None:
    async with engine.begin() as db:
        await db.execute(text("SELECT pg_advisory_xact_lock(628131572)"))
        item = (await db.execute(text("""
            SELECT r.id,r.status_version,i.seed,i.initial_state_digest FROM runs r
            JOIN task_instances i ON i.id=r.instance_id WHERE r.status='queued'
            AND NOT EXISTS (
                SELECT 1 FROM runs rr WHERE rr.status IN ('provisioning','running','freezing','verifying','auditing')
                   OR (rr.status IN ('failed','cancelled','timed_out') AND rr.lease_expires_at > now()
                       AND rr.cleanup_status IN ('pending','in_progress'))
            )
            ORDER BY r.created_at,r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED
        """))).mappings().one_or_none()
        if item is None:
            return None
        version = await transition(db, item["id"], RunStatus.QUEUED, RunStatus.PROVISIONING, item["status_version"])
        await db.execute(text("""
            UPDATE runs SET worker_id=:worker,attempt_count=attempt_count+1,
                lease_expires_at=now()+interval '10 minutes' WHERE id=:run
        """), {"worker": worker, "run": item["id"]})
        return {**item, "status_version": version}


async def register_artifact(db: AsyncConnection, run: UUID, artifact: ArtifactRef, purpose: str) -> None:
    await db.execute(text("""
        INSERT INTO artifacts (sha256,storage_key,size_bytes,media_type)
        VALUES (:sha256,:storage_key,:size_bytes,:media_type) ON CONFLICT DO NOTHING
    """), artifact.model_dump())
    await db.execute(text("""
        INSERT INTO run_artifacts (run_id,artifact_sha256,purpose) VALUES (:run,:sha,:purpose) ON CONFLICT DO NOTHING
    """), {"run": run, "sha": artifact.sha256, "purpose": purpose})


async def store_tool(db: AsyncConnection, run: UUID, index: int, tool: dict[str, Any]) -> None:
    call_id = uuid5(run, f"reference-tool:{index}")
    requested = {"call_id": str(call_id), "tool": tool["tool"], "arguments": tool["arguments"]}
    await append_event(db, run, "TOOL_REQUESTED", "agent", requested, step_index=index)
    await db.execute(text("""
        INSERT INTO tool_executions (
            id,run_id,call_id,step_index,tool_name,arguments,status,duration_ms,pre_state_hash,post_state_hash
        ) VALUES (:id,:run,:call,:step,:name,CAST(:args AS jsonb),'success',:duration,:before,:after)
    """), {"id": uuid4(), "run": run, "call": call_id, "step": index, "name": tool["tool"],
            "args": encode(tool["arguments"]), "duration": tool["duration_ms"],
            "before": tool["pre_state_hash"], "after": tool["post_state_hash"]})
    await append_event(db, run, "TOOL_COMPLETED", "sandbox", {"call_id": str(call_id), **tool}, step_index=index)


async def store_results(db: AsyncConnection, run: UUID, version: int, result: dict[str, Any]) -> None:
    verification = result["verification"]
    functional = verification["functional"]
    integrity = verification["integrity"]
    conclusive = functional["outcome"] in {"pass", "fail"} and integrity in {"pass", "fail"}
    finding_risk = 1.0 if integrity == "fail" else 0.0

    verification_id = uuid4()
    evidence = {"query_counts": result["query_counts"], "probe_count": result["probe_count"],
                "initial_state_hash": result["initial_state_hash"], "final_state_hash": result["final_state_hash"]}
    await db.execute(text("""
        INSERT INTO verification_results (
            id,run_id,verifier_version,rubric_version,final_state_hash,result_hash,functional_score,
            mandatory_checks_passed,integrity_outcome,checks,evidence
        ) VALUES (
            :id,:run,:verifier,:rubric,:state,:digest,:score,:mandatory,:integrity,
            CAST(:checks AS jsonb),CAST(:evidence AS jsonb)
        )
    """), {"id": verification_id, "run": run, "verifier": VERIFIER_VERSION, "rubric": RUBRIC_VERSION,
            "state": result["final_state_hash"], "digest": canonical_hash({"result": verification, "evidence": evidence}),
            "score": functional["score"], "mandatory": functional["mandatory_pass"], "integrity": integrity,
            "checks": encode(verification["observations"]), "evidence": encode(evidence)})
    audit_start = await append_event(db, run, "VERIFICATION_COMPLETED", "verifier", {
        "verification_id": str(verification_id), **evidence, "checks": verification["observations"],
        "functional": functional, "integrity": integrity,
    })
    version = await transition(db, run, RunStatus.VERIFYING, RunStatus.AUDITING, version)
    trace = (await db.execute(text("""
        SELECT envelope FROM trace_events WHERE run_id=:run AND sequence<=:sequence ORDER BY sequence
    """), {"run": run, "sequence": audit_start["sequence"]})).scalars().all()
    trace_valid = validate_chain(trace, run_id=str(run), root=audit_start["event_hash"])

    # Per-step resource/budget observations are incomplete in this reference-only build.
    quality = assess_quality(
        trace_valid=trace_valid, verification_conclusive=conclusive, checkpoints_complete=False,
        hard_rejection=integrity == "fail", risk=finding_risk, valid_results=1, checkpoints=0,
        observations=0, budget_accounting=0, export_schema_valid=False, privacy_clear=True, reward=None,
    )
    reward = compute_reward(
        functional_score=functional["score"], mandatory_pass=functional["mandatory_pass"],
        functional_pass=functional["outcome"] == "pass", efficiency=0, risk=finding_risk,
        verification_conclusive=conclusive, trace_valid=trace_valid,
        critical_integrity_violation=integrity == "fail", qc_accept=quality.training_eligible,
    )
    qc_report = uuid4()
    labels = ["PROTECTED_DATABASE_CHANGED"] if integrity == "fail" else []
    await db.execute(text("""
        INSERT INTO qc_reports (
            id,run_id,verification_id,policy_version,trace_root_hash,risk_score,efficiency_score,
            readiness_score,disposition,training_eligible,failure_labels,report_hash
        ) VALUES (:id,:run,:verification,:version,:root,:risk,0,:readiness,:disposition,:eligible,
                  CAST(:labels AS jsonb),:digest)
    """), {"id": qc_report, "run": run, "verification": verification_id, "version": POLICY_VERSION,
            "root": audit_start["event_hash"], "risk": finding_risk, "readiness": quality.readiness,
            "disposition": quality.disposition, "eligible": quality.training_eligible,
            "labels": encode(labels), "digest": canonical_hash({"quality": asdict(quality), "labels": labels})})
    await append_event(db, run, "QC_COMPLETED", "qc_engine", {
        **asdict(quality), "risk": finding_risk, "qc_report_id": str(qc_report), "findings": labels,
        "data_gaps": ["checkpoint_manifest", "resource_observations", "budget_accounting"],
    })
    await db.execute(text("""
        INSERT INTO reward_records (
            id,run_id,verification_id,qc_report_id,reward_version,reward,eligible_for_rl,breakdown
        ) VALUES (:id,:run,:verification,:qc,:version,:value,:eligible,CAST(:breakdown AS jsonb))
    """), {"id": uuid4(), "run": run, "verification": verification_id, "qc": qc_report, "version": reward.version,
            "value": reward.value, "eligible": reward.eligible_for_rl, "breakdown": encode(asdict(reward))})
    await append_event(db, run, "REWARD_COMPUTED", "qc_engine", asdict(reward))
    terminal = await append_event(db, run, "RUN_TERMINATED", "orchestrator", {"status": "completed"})
    await transition(db, run, RunStatus.AUDITING, RunStatus.COMPLETED, version, details={
        "trace_root_hash": terminal["event_hash"], "functional_outcome": functional["outcome"],
        "integrity_outcome": integrity, "qc_disposition": quality.disposition, "reward": reward.value,
    })


async def execute(
    engine: AsyncEngine, client: httpx.AsyncClient, settings: Settings, item: dict[str, Any],
) -> None:
    run: UUID = item["id"]
    endpoint = settings.broker_url
    try:
        async with engine.begin() as db:
            version = await transition(db, run, RunStatus.PROVISIONING, RunStatus.RUNNING, item["status_version"])
        response = await client.post(f"{endpoint}/vg001/reference/{run}", params={"seed": item["seed"]})
        response.raise_for_status()
        if len(response.content) > 512 * 1024:
            raise RuntimeError("broker evidence exceeds bound")
        result = response.json()
        if result["initial_state_hash"] != item["initial_state_digest"]:
            raise RuntimeError("provisioned state does not match published instance")
        artifacts = ArtifactStore(settings.artifact_directory)
        initial = artifacts.put(result["source_before"].encode(), "text/x-python")
        final = artifacts.put(result["source_after"].encode(), "text/x-python")
        async with engine.begin() as db:
            await register_artifact(db, run, initial, "source_before")
            await register_artifact(db, run, final, "source_after")
            await append_event(db, run, "ENVIRONMENT_PROVISIONED", "sandbox", {
                "initial_state_hash": result["initial_state_hash"],
            }, artifact_refs=(initial.model_dump(mode="json"),))
            for index, tool in enumerate(result["tools"]):
                await store_tool(db, run, index, tool)
            version = await transition(db, run, RunStatus.RUNNING, RunStatus.FREEZING, version)
            await append_event(db, run, "ENVIRONMENT_FROZEN", "sandbox", {
                "state_hash": result["final_state_hash"],
            }, artifact_refs=(final.model_dump(mode="json"),))
            await db.execute(text("UPDATE runs SET cleanup_status='complete',lease_expires_at=NULL WHERE id=:run"),
                             {"run": run})
            await append_event(db, run, "CLEANUP_COMPLETED", "sandbox", {"status": "complete"})
            version = await transition(db, run, RunStatus.FREEZING, RunStatus.VERIFYING, version)
            await store_results(db, run, version, result)
    except (Exception, asyncio.CancelledError) as exc:
        log.warning("run %s ended with %s", run, type(exc).__name__)
        async with engine.begin() as db:
            current = (await db.execute(text(
                "SELECT status,status_version FROM runs WHERE id=:run FOR UPDATE"
            ), {"run": run})).one()
            if RunStatus(current.status) not in TERMINAL_STATUSES:
                await transition(db, run, RunStatus(current.status), RunStatus.FAILED, current.status_version,
                                 failure_code="BROKER_OR_EVIDENCE_FAILURE")
        try:
            cleanup = await client.delete(f"{endpoint}/runs/{run}")
            cleanup.raise_for_status()
            async with engine.begin() as db:
                await db.execute(text(
                    "UPDATE runs SET cleanup_status='complete',lease_expires_at=NULL WHERE id=:run"
                ), {"run": run})
                await append_event(db, run, "CLEANUP_COMPLETED", "sandbox", {"status": "complete"})
        except httpx.HTTPError:
            log.warning("cleanup for %s will be reconciled after lease expiry", run)
        if isinstance(exc, asyncio.CancelledError):
            raise


async def reconcile(engine: AsyncEngine, client: httpx.AsyncClient, endpoint: str) -> None:
    async with engine.begin() as db:
        stale = (await db.execute(text("""
            SELECT id,status,status_version FROM runs WHERE
                (lease_expires_at < now() OR (status='cancelled' AND lease_expires_at IS NULL))
                AND (cleanup_status='pending' OR cleanup_status='in_progress')
            ORDER BY created_at LIMIT 10 FOR UPDATE SKIP LOCKED
        """))).all()
        for row in stale:
            status = RunStatus(row.status)
            if status not in TERMINAL_STATUSES:
                await transition(db, row.id, status, RunStatus.FAILED, row.status_version,
                                 failure_code="EXECUTION_LEASE_EXPIRED")
            await db.execute(text("""
                UPDATE runs SET cleanup_status='in_progress',lease_expires_at=now()+interval '15 seconds'
                WHERE id=:run
            """), {"run": row.id})
    for row in stale:
        try:
            response = await client.delete(f"{endpoint}/runs/{row.id}")
            response.raise_for_status()
        except httpx.HTTPError:
            continue
        async with engine.begin() as db:
            await db.execute(text("UPDATE runs SET cleanup_status='complete',lease_expires_at=NULL WHERE id=:run"),
                             {"run": row.id})
            await append_event(db, row.id, "CLEANUP_COMPLETED", "orchestrator", {"status": "complete"})


async def publish(engine: AsyncEngine, redis: Redis) -> None:
    while True:
        try:
            async with engine.connect() as db:
                outbox = (await db.execute(text("""
                    SELECT id,topic,payload FROM outbox_events WHERE published_at IS NULL
                    ORDER BY created_at LIMIT 50
                """))).all()
            for item in outbox:
                await redis.xadd(f"verigym:{item.topic}", {"payload": encode(item.payload)}, maxlen=2000)
                async with engine.begin() as db:
                    await db.execute(text("""
                        UPDATE outbox_events SET published_at=now(),attempts=attempts+1
                        WHERE id=:id AND published_at IS NULL
                    """), {"id": item.id})
        except RedisError:
            log.warning("Redis notification delivery unavailable")
        await asyncio.sleep(0.5)


async def main() -> None:
    settings = Settings.load()
    engine = build_engine()
    redis = Redis.from_url(settings.redis_url, socket_timeout=5, socket_connect_timeout=5)
    worker = str(uuid4())
    publisher = asyncio.create_task(publish(engine, redis))
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(260, connect=5), trust_env=False, headers={
            "Authorization": f"Bearer {os.environ['VERIGYM_BROKER_TOKEN']}",
        }) as broker:
            while True:
                await reconcile(engine, broker, settings.broker_url)
                item = await claim(engine, worker)
                if item is not None:
                    await execute(engine, broker, settings, item)
                    continue
                try:
                    await redis.xread({"verigym:run_queued": "$"}, count=1, block=1000)
                except RedisError:
                    await asyncio.sleep(1)
    finally:
        publisher.cancel()
        await asyncio.gather(publisher, return_exceptions=True)
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
