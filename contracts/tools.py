from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from contracts.common import ArtifactRef, Hash256, StrictModel, ToolStatus


class BashArgs(StrictModel):
    command: str = Field(min_length=1, max_length=16384)
    cwd: str = "/workspace"
    timeout_ms: int = Field(default=15000, ge=100, le=60000)


class SQLQueryArgs(StrictModel):
    database: str = "app"
    query: str = Field(min_length=1, max_length=16384)
    parameters: list[JsonValue] = Field(default_factory=list, max_length=100)
    max_rows: int = Field(default=100, ge=1, le=1000)
    timeout_ms: int = Field(default=5000, ge=100, le=15000)


class FileEditArgs(StrictModel):
    path: str = Field(min_length=1, max_length=1024)
    operation: Literal["create", "replace", "patch", "delete"]
    content: str | None = Field(default=None, max_length=131072)
    expected_sha256: Hash256 | None = None

    @model_validator(mode="after")
    def validate_operation(self) -> Self:
        if (self.operation != "create") != (self.expected_sha256 is not None):
            raise ValueError("expected_sha256 is required for existing files")
        if (self.operation != "delete") != (self.content is not None):
            raise ValueError("content is required for create, replace or patch")
        return self


class HTTPRequestArgs(StrictModel):
    service: str
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"]
    path: str = Field(min_length=1, max_length=2048)
    headers: dict[str, str] = Field(default_factory=dict, max_length=16)
    body: JsonValue | None = None
    timeout_ms: int = Field(default=5000, ge=100, le=15000)


class BashCall(StrictModel):
    tool: Literal["bash"]
    args: BashArgs


class SQLQueryCall(StrictModel):
    tool: Literal["sql_query"]
    args: SQLQueryArgs


class FileEditCall(StrictModel):
    tool: Literal["file_edit"]
    args: FileEditArgs


class HTTPRequestCall(StrictModel):
    tool: Literal["http_request"]
    args: HTTPRequestArgs


ToolCall = Annotated[BashCall | SQLQueryCall | FileEditCall | HTTPRequestCall, Field(discriminator="tool")]


class ToolRequest(StrictModel):
    call_id: UUID
    run_id: UUID
    step_index: int = Field(ge=0)
    call: ToolCall


class ResourceUsage(StrictModel):
    cpu_time_ms: int = Field(ge=0)
    wall_time_ms: int = Field(ge=0)
    peak_memory_bytes: int = Field(ge=0)
    read_bytes: int = Field(ge=0)
    write_bytes: int = Field(ge=0)


class ToolResult(StrictModel):
    call_id: UUID
    run_id: UUID
    status: ToolStatus
    exit_code: int | None
    error_code: str | None
    stdout_preview: str
    stderr_preview: str
    output_truncated: bool
    output_artifact: ArtifactRef | None
    result_data: JsonValue | None
    resource_usage: ResourceUsage
    pre_state_hash: Hash256
    post_state_hash: Hash256
    duration_ms: int = Field(ge=0)
