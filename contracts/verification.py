from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue

from contracts.common import (
    ArtifactRef, FunctionalOutcome, Hash256, IntegrityOutcome, Score, StrictModel,
)


class CheckResult(StrictModel):
    check_id: str
    status: Literal["pass", "fail", "error"]
    category: str
    mandatory: bool
    weight: float = Field(gt=0, le=1, allow_inf_nan=False)
    expected: JsonValue | None
    observed: JsonValue | None
    evidence_refs: list[ArtifactRef]
    failure_code: str | None = None


class VerificationResult(StrictModel):
    run_id: UUID
    verifier_version: str
    rubric_version: str
    final_state_hash: Hash256
    checks: list[CheckResult]
    functional_score: Score
    mandatory_checks_passed: bool
    functional_outcome: FunctionalOutcome
    integrity_outcome: IntegrityOutcome
    result_hash: Hash256
