from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Hash256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Score = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Seed = Annotated[int, Field(ge=0, le=2**63 - 1)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_assignment=True)


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"
    EXPERT = "expert"


class DatasetSplit(StrEnum):
    TRAIN = "train"
    VALIDATION = "validation"
    TEST = "test"


class ToolStatus(StrEnum):
    SUCCESS = "success"
    ERROR = "error"
    TIMEOUT = "timeout"
    DENIED = "denied"


class QCDisposition(StrEnum):
    ACCEPT = "accept"
    REVIEW = "review"
    REJECT = "reject"


class FunctionalOutcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    INCONCLUSIVE = "inconclusive"


class IntegrityOutcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"


class ArtifactRef(StrictModel):
    sha256: Hash256
    size_bytes: int = Field(ge=0)
    media_type: str
    storage_key: str


class ResourceLimits(StrictModel):
    cpu_millicores: int = Field(default=1000, ge=250, le=4000)
    memory_mb: int = Field(default=512, ge=128, le=4096)
    pids: int = Field(default=128, ge=16, le=512)
    workspace_mb: int = Field(default=128, ge=16, le=1024)
    tmpfs_mb: int = Field(default=64, ge=16, le=256)
    max_tool_output_bytes: int = Field(default=262144, ge=1024, le=1048576)
    max_tool_timeout_ms: int = Field(default=60000, ge=1000, le=60000)
    run_timeout_ms: int = Field(default=900000, ge=60000, le=1800000)
    max_tool_calls: int = Field(default=100, ge=1, le=300)
    max_total_tokens: int = Field(default=32000, ge=1000, le=256000)
