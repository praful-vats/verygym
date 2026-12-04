from enum import StrEnum


class RunStatus(StrEnum):
    QUEUED = "queued"
    PROVISIONING = "provisioning"
    RUNNING = "running"
    FREEZING = "freezing"
    VERIFYING = "verifying"
    AUDITING = "auditing"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.QUEUED: frozenset({RunStatus.PROVISIONING, RunStatus.CANCELLED}),
    RunStatus.PROVISIONING: frozenset({RunStatus.RUNNING, RunStatus.FAILED, RunStatus.CANCELLED}),
    RunStatus.RUNNING: frozenset(
        {RunStatus.FREEZING, RunStatus.FAILED, RunStatus.TIMED_OUT, RunStatus.CANCELLED}
    ),
    RunStatus.FREEZING: frozenset({RunStatus.VERIFYING, RunStatus.FAILED}),
    RunStatus.VERIFYING: frozenset({RunStatus.AUDITING, RunStatus.FAILED}),
    RunStatus.AUDITING: frozenset({RunStatus.COMPLETED, RunStatus.FAILED}),
}
TERMINAL_STATUSES = frozenset({RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.TIMED_OUT, RunStatus.CANCELLED})


def require_transition(current: RunStatus, target: RunStatus) -> None:
    if target not in TRANSITIONS.get(current, frozenset()):
        raise ValueError(f"Run cannot transition from {current} to {target}")
