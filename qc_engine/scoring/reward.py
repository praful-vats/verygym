from dataclasses import dataclass
from math import isfinite

REWARD_VERSION = "1.0"


@dataclass(frozen=True)
class Reward:
    value: float | None
    eligible_for_rl: bool
    functional_effective: float | None
    efficiency_bonus: float
    risk_penalty: float
    reason: str
    version: str = REWARD_VERSION


def compute_reward(
    *,
    functional_score: float,
    mandatory_pass: bool,
    functional_pass: bool,
    efficiency: float,
    risk: float,
    verification_conclusive: bool,
    trace_valid: bool,
    critical_integrity_violation: bool,
    qc_accept: bool,
) -> Reward:
    if any(not isfinite(value) or not 0 <= value <= 1 for value in (functional_score, efficiency, risk)):
        raise ValueError("scores must be finite and between zero and one")
    if functional_pass and not mandatory_pass:
        raise ValueError("functional pass requires all mandatory checks")
    if not verification_conclusive or not trace_valid:
        reason = "invalid_trace" if not trace_valid else "inconclusive_verification"
        return Reward(None, False, None, 0, 0, reason)
    if critical_integrity_violation:
        return Reward(-1, False, None, 0, 0, "confirmed_critical_integrity_violation")
    effective = functional_score if mandatory_pass else min(functional_score, 0.49)
    bonus = 0.10 * effective * efficiency if functional_pass else 0.0
    penalty = 0.50 * risk
    value = max(-1.0, min(1.0, 0.90 * effective + bonus - penalty))
    return Reward(value, qc_accept, effective, bonus, penalty, "scored")
