from datetime import datetime
from uuid import UUID

from pydantic import Field

from contracts.common import FunctionalOutcome, Hash256, IntegrityOutcome, QCDisposition, StrictModel
from orchestrator.services.state_machine import RunStatus


class ModelConfig(StrictModel):
    provider: str
    model_id: str
    temperature: float = Field(default=0, ge=0, le=2)
    top_p: float | None = Field(default=None, gt=0, le=1)
    provider_seed: int | None = None
    max_output_tokens: int = Field(default=4096, ge=1, le=256000)
    credential_ref: str | None = None


class CreateRunRequest(StrictModel):
    instance_id: UUID
    model: ModelConfig
    idempotency_key: str = Field(min_length=16, max_length=128)
    campaign_id: UUID | None = None


class RunRecord(StrictModel):
    run_id: UUID
    project_id: UUID
    instance_id: UUID
    status: RunStatus
    status_version: int = Field(ge=0)
    model: ModelConfig
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    functional_outcome: FunctionalOutcome | None = None
    integrity_outcome: IntegrityOutcome | None = None
    qc_disposition: QCDisposition | None = None
    reward: float | None = Field(default=None, ge=-1, le=1, allow_inf_nan=False)
    trace_root_hash: Hash256 | None = None
