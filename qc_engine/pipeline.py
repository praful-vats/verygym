from dataclasses import dataclass
from math import isfinite
from typing import Literal

POLICY_VERSION = "1.0"


@dataclass(frozen=True)
class Quality:
    disposition: Literal["accept", "review", "reject"]
    readiness: float
    training_eligible: bool


def assess_quality(
    *,
    trace_valid: bool,
    verification_conclusive: bool,
    checkpoints_complete: bool,
    hard_rejection: bool,
    risk: float,
    valid_results: float,
    checkpoints: float,
    observations: float,
    budget_accounting: float,
    export_schema_valid: bool,
    privacy_clear: bool,
    reward: float | None,
) -> Quality:
    for value in (risk, valid_results, checkpoints, observations, budget_accounting):
        if not isfinite(value) or not 0 <= value <= 1:
            raise ValueError("QC fractions must be finite and between zero and one")
    readiness = (
        0.35 * trace_valid + 0.20 * valid_results + 0.20 * checkpoints
        + 0.15 * observations + 0.10 * budget_accounting
    ) * (1 - risk)
    if hard_rejection or not trace_valid or risk >= 0.60:
        return Quality("reject", readiness, False)
    if not verification_conclusive or not checkpoints_complete or risk >= 0.25 or readiness < 0.80:
        return Quality("review", readiness, False)
    return Quality(
        "accept", readiness, reward is not None and isfinite(reward) and -1 <= reward <= 1
        and export_schema_valid and privacy_clear
    )
