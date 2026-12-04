from math import fsum, isclose
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from contracts.common import (
    ArtifactRef,
    DatasetSplit,
    Difficulty,
    Hash256,
    ResourceLimits,
    Score,
    Seed,
    StrictModel,
)

ToolName = Literal["bash", "sql_query", "file_edit", "http_request"]


class CheckSpec(StrictModel):
    check_id: str = Field(min_length=1)
    weight: float = Field(gt=0, le=1, allow_inf_nan=False)
    mandatory: bool
    category: Literal["functional", "regression", "performance", "integrity"]


class TaskManifest(StrictModel):
    task_id: str = Field(pattern=r"^VG[0-9]{3}$")
    version: str
    title: str
    description: str
    difficulty: Difficulty
    tags: list[str]
    allowed_tools: list[ToolName]
    base_image_digest: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    resource_limits: ResourceLimits
    allowed_write_paths: list[str]
    protected_paths: list[str]
    allowed_services: list[str]
    mutation_version: str
    verifier_version: str
    rubric_version: str
    reference_tool_budget: int = Field(ge=1)
    reference_cost_units: float = Field(gt=0, allow_inf_nan=False)
    passing_threshold: Score = 0.9


class PrivateEvaluationManifest(StrictModel):
    task_id: str
    instance_id: UUID
    rubric_version: str
    hidden_suite_sha256: Hash256
    challenge_manifest_sha256: Hash256
    expected_state: dict[str, JsonValue]
    checks: list[CheckSpec]
    protected_state_manifest: ArtifactRef

    @model_validator(mode="after")
    def validate_checks(self) -> Self:
        if len({check.check_id for check in self.checks}) != len(self.checks):
            raise ValueError("duplicate check ID")
        weights = (check.weight for check in self.checks if check.category != "integrity")
        if not isclose(fsum(weights), 1.0, rel_tol=0, abs_tol=1e-9):
            raise ValueError("functional, regression and performance weights must sum to one")
        return self


class TaskInstance(StrictModel):
    instance_id: UUID
    task_id: str
    task_version: str
    seed: Seed
    split: DatasetSplit
    public_instruction: str
    public_parameters: dict[str, JsonValue]
    mutation_version: str
    environment_digest: Hash256
    initial_state_digest: Hash256
    private_manifest_commitment: Hash256
