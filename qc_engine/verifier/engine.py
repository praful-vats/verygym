from dataclasses import dataclass
from math import fsum, isclose
from typing import Literal


@dataclass(frozen=True)
class Observation:
    check_id: str
    weight: float
    mandatory: bool
    status: Literal["pass", "fail", "error"]


@dataclass(frozen=True)
class FunctionalVerdict:
    score: float
    mandatory_pass: bool
    outcome: Literal["pass", "fail", "inconclusive"]


def assess(observations: tuple[Observation, ...], threshold: float = 0.9) -> FunctionalVerdict:
    if not 0 <= threshold <= 1:
        raise ValueError("invalid passing threshold")
    if not observations or any(not 0 < check.weight <= 1 for check in observations):
        raise ValueError("require checks with positive weights")
    if len({check.check_id for check in observations}) != len(observations):
        raise ValueError("duplicate check identifier")
    if not isclose(fsum(check.weight for check in observations), 1, rel_tol=0, abs_tol=1e-9):
        raise ValueError("check weights must sum to one")
    if any(check.status not in {"pass", "fail", "error"} for check in observations):
        raise ValueError("unknown observation status")
    mandatory_pass = all(check.status == "pass" for check in observations if check.mandatory)
    score = min(1.0, fsum(check.weight for check in observations if check.status == "pass"))
    if any(check.status == "error" for check in observations):
        return FunctionalVerdict(score, mandatory_pass, "inconclusive")
    return FunctionalVerdict(score, mandatory_pass, "pass" if mandatory_pass and score >= threshold else "fail")
