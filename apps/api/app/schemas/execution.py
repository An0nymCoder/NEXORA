from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MissionApprovalBindingResponse(BaseModel):
    mission_id: uuid.UUID
    plan_version: int
    plan_checksum: str
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None
    execution_readiness: str
    valid: bool
    reasons: list[str] = Field(default_factory=list)


class ExecutionPrepareResponse(BaseModel):
    mission_id: uuid.UUID
    organization_id: uuid.UUID
    plan_version: int
    plan_checksum: str
    execution_readiness: str
    runtime_enabled: bool
    auto_execution_enabled: bool
    wave_count: int
    waves: list[dict[str, Any]]
    prepared_session_ids: list[uuid.UUID]
    blocked_missions: list[uuid.UUID]


class DeliverableCreateRequest(BaseModel):
    deliverable_type: Literal[
        "file", "report", "analysis", "document", "structured_result", "resource_ref"
    ]
    title: str = Field(..., min_length=2, max_length=240)
    content_summary: str = ""
    resource_uri: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)
    produced_by_agent_id: uuid.UUID | None = None


class DeliverableValidateRequest(BaseModel):
    decision: Literal["validated", "rejected"]


class DeliverableStoreRequest(BaseModel):
    deliverable_type: Literal[
        "file", "report", "analysis", "document", "structured_result", "resource_ref"
    ]
    title: str = Field(..., min_length=2, max_length=240)
    filename: str = Field(..., min_length=1, max_length=180)
    content_text: str | None = None
    content_base64: str | None = None
    content_type: str | None = Field(default=None, max_length=120)
    content_summary: str = ""
    produced_by_agent_id: uuid.UUID | None = None
    sync_now: bool = True

    @model_validator(mode="after")
    def validate_single_content_source(self) -> DeliverableStoreRequest:
        has_text = self.content_text is not None
        has_b64 = self.content_base64 is not None
        if has_text == has_b64:
            raise ValueError(
                "Fournir exactement un champ parmi 'content_text' ou 'content_base64'."
            )
        return self


class DriveStorageStatusResponse(BaseModel):
    backend: Literal["disabled", "local_rclone"]
    local_root: str
    local_root_exists: bool
    local_root_writable: bool
    rclone_available: bool
    rclone_sync_enabled: bool
    rclone_remote_name: str
    rclone_remote: str
    max_file_bytes: int
    api_upload_max_bytes: int
    sync_mode: str


class DeliverableSyncResponse(BaseModel):
    deliverable_id: uuid.UUID
    sync_status: str
    sync_error: str | None = None
    synced_at: str | None = None
    rclone_remote_path: str | None = None


class DeliverableRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    mission_id: uuid.UUID
    produced_by_agent_id: uuid.UUID | None
    deliverable_type: str
    title: str
    content_summary: str
    resource_uri: str | None
    payload_json: dict[str, Any]
    sha256_digest: str | None
    validation_status: str
    validated_by_user_id: uuid.UUID | None
    validated_at: datetime | None
    created_at: datetime


class SkillExecutionVerifyRequest(BaseModel):
    skill_id: uuid.UUID
    agent_id: uuid.UUID
    mission_id: uuid.UUID | None = None
    requested_permissions: list[str] = Field(default_factory=list)
    arguments: dict[str, Any] = Field(default_factory=dict)
    simulate: bool = True


class SkillExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    mission_id: uuid.UUID | None
    skill_id: uuid.UUID
    agent_id: uuid.UUID | None
    skill_slug: str
    skill_version: str
    sha256_hash: str
    granted_permissions: list[str]
    status: str
    is_simulated: bool
    result_summary: str
    error_message: str | None
    executed_at: datetime
