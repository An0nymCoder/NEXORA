from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RuntimeKind = Literal["antigravity_cli", "fake_runtime"]
RuntimeSessionStatus = Literal[
    "pending",
    "running",
    "waiting_permission",
    "completed",
    "failed",
    "interrupted",
    "timed_out",
]
RuntimeEventType = Literal[
    "runtime.session_started",
    "runtime.progress",
    "runtime.tool_requested",
    "runtime.permission_required",
    "runtime.error",
    "runtime.session_completed",
    "runtime.session_interrupted",
]
ToolPermissionPolicy = Literal["strict"]
PilotAgentSlug = Literal["awa", "moussa", "fatou", "aminata", "cheikh"]


class RuntimeIdentity(BaseModel):
    """Explicit identification of the runtime implementation and simulation status."""

    model_config = ConfigDict(extra="forbid")

    runtime_name: str
    adapter_kind: RuntimeKind
    binary_path: str | None = None
    is_simulated: bool
    version: str | None = None
    sandbox_required: bool = True
    tool_permission_required: ToolPermissionPolicy = "strict"


class RuntimeUsageStats(BaseModel):
    """Token and compute telemetry reported by a runtime session."""

    model_config = ConfigDict(extra="forbid")

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    thinking_tokens: int = Field(default=0, ge=0)
    cache_read_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class RuntimeInstructionRequest(BaseModel):
    """Validated runtime execution request governed by NEXORA backend rules."""

    model_config = ConfigDict(extra="forbid")

    session_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    prompt: str = Field(..., min_length=1, max_length=32000)
    agent_slug: PilotAgentSlug = "awa"
    mission_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    workspace_path: Path
    sandbox_enabled: bool = True
    tool_permission: ToolPermissionPolicy = "strict"
    disable_slash_commands: bool = True
    no_server: bool = True
    use_plan_mode: bool = False
    timeout_seconds: int = Field(default=60, ge=5, le=600)
    max_output_bytes: int = Field(default=524_288, ge=4096, le=10_485_760)
    json_schema: dict[str, Any] | None = None
    model_name: str | None = None
    effort: Literal["none", "low", "medium", "high", "xhigh", "max"] | None = None
    external_conversation_id: str | None = None
    allowed_skill_slugs: list[str] = Field(default_factory=list)
    extra_cli_flags: list[str] = Field(default_factory=list)

    @field_validator("model_name", "external_conversation_id")
    @classmethod
    def validate_safe_cli_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        if stripped.startswith("-") or not re.fullmatch(r"[a-zA-Z0-9._:-]{1,120}", stripped):
            raise ValueError(f"Unsafe or malformed CLI identifier '{value}'.")
        return stripped

    @field_validator("prompt")
    @classmethod
    def validate_prompt(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Prompt must not contain NUL bytes.")
        stripped = value.strip()
        if not stripped:
            raise ValueError("Prompt cannot be blank.")
        return stripped

    @model_validator(mode="after")
    def validate_governance_invariants(self) -> RuntimeInstructionRequest:
        if not self.sandbox_enabled:
            raise ValueError("Runtime execution without sandbox is forbidden in NEXORA.")
        if self.tool_permission != "strict":
            raise ValueError("Runtime toolPermission must be 'strict'.")
        if self.use_plan_mode and self.disable_slash_commands:
            raise ValueError(
                "--mode plan cannot be combined with --disable-slash-commands in Antigravity CLI."
            )
        if self.extra_cli_flags:
            raise ValueError(
                "Arbitrary CLI flags are forbidden; all Antigravity flags are adapter-controlled."
            )
        return self


class RuntimeEvent(BaseModel):
    """Normalized NEXORA runtime event emitted during a runtime session."""

    model_config = ConfigDict(extra="forbid")

    event_type: RuntimeEventType
    session_id: uuid.UUID
    external_session_id: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    is_simulated: bool = False
    sequence: int = Field(default=1, ge=1)
    step_type: str | None = None
    text_delta: str | None = None
    tool_name: str | None = None
    tool_call_id: str | None = None
    permission_resource: str | None = None
    permission_request_id: str | None = None
    observed_permission_mode: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    usage: RuntimeUsageStats | None = None
    raw_event_kind: str | None = None


class RuntimeSessionHandle(BaseModel):
    """Active session metadata returned when launching a runtime session."""

    model_config = ConfigDict(extra="forbid")

    session_id: uuid.UUID
    identity: RuntimeIdentity
    status: RuntimeSessionStatus
    workspace_path: str
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    external_session_id: str | None = None


class RuntimeExecutionResult(BaseModel):
    """Final normalized outcome of a runtime session."""

    model_config = ConfigDict(extra="forbid")

    session_id: uuid.UUID
    external_session_id: str | None = None
    identity: RuntimeIdentity
    status: RuntimeSessionStatus
    response_text: str = ""
    structured_output: dict[str, Any] | None = None
    observed_permission_mode: str | None = None
    sandbox_enforced: bool = True
    duration_ms: int = Field(default=0, ge=0)
    usage: RuntimeUsageStats = Field(default_factory=RuntimeUsageStats)
    tool_requests: list[dict[str, Any]] = Field(default_factory=list)
    permission_requests: list[dict[str, Any]] = Field(default_factory=list)
    deliverable_paths: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    is_simulated: bool = False
    events: list[RuntimeEvent] = Field(default_factory=list)


class RuntimeSessionSummary(BaseModel):
    """Persisted PostgreSQL runtime session view for governance API responses."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    runtime_name: str
    adapter_kind: str
    is_simulated: bool
    binary_path: str | None
    external_session_id: str | None
    mission_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    agent_slug: str
    workspace_path: str
    status: str
    sandbox_enabled: bool
    tool_permission_mode: str
    observed_permission_mode: str | None
    usage_stats: dict[str, Any]
    result_summary: str
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RuntimeStatusResponse(BaseModel):
    """Read-only runtime status payload (no execution triggered)."""

    configured_binary_path: str
    binary_present: bool
    runtime_enabled: bool
    required_tool_permission: ToolPermissionPolicy
    max_concurrent_sessions: int
    default_timeout_seconds: int
    workspaces_root: str
    sandbox_mode: Literal["docker", "host"] = "docker"
    docker_image: str = "nexora-runtime-sandbox:local"
    sandbox_network_mode: Literal["none"] = "none"
    docker_available: bool = False
    sandbox_image_present: bool = False
    seccomp_profile_present: bool = False
    cgroup_v2_available: bool = False
    lot_1_agents: list[str] = Field(default_factory=list)
