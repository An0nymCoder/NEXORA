from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.orchestration.state_machine import MissionPriority, MissionStatus
from app.schemas.conversations import ConversationMessageItem, ConversationSummary


class DeliverableRef(BaseModel):
    label: str = Field(..., min_length=1, max_length=200)
    location: str = Field(..., min_length=1, max_length=500)
    kind: str = Field(default="document", max_length=64)


class MissionLogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    mission_id: uuid.UUID
    entry_type: str
    from_status: str | None
    to_status: str | None
    actor_user_id: uuid.UUID | None
    actor_agent_id: uuid.UUID | None
    message: str
    details: dict[str, Any]
    created_at: datetime


class MissionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID | None
    parent_mission_id: uuid.UUID | None
    department_id: uuid.UUID
    department_slug: str
    department_name: str
    department_color: str
    assigned_agent_id: uuid.UUID
    assigned_agent_slug: str
    assigned_agent_name: str
    delegated_by_agent_slug: str | None = None
    title: str
    description: str
    objective: str
    original_ceo_request: str
    priority: str
    status: str
    expected_result: str
    expected_deliverables: list[str]
    acceptance_criteria: list[str]
    execution_summary: str
    execution_error: str | None
    deliverable_refs: list[dict[str, Any]]
    requires_ceo_approval: bool
    approval_notes: str
    due_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    subtasks_count: int = 0
    depends_on_ids: list[uuid.UUID] = Field(default_factory=list)


class MissionDetailResponse(BaseModel):
    mission: MissionSummary
    subtasks: list[MissionSummary]
    dependencies: list[MissionSummary]
    blocks: list[MissionSummary]
    logs: list[MissionLogItem]


class MissionListResponse(BaseModel):
    items: list[MissionSummary]
    total: int
    counts_by_status: dict[str, int]


class MissionCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(default="", max_length=4000)
    objective: str = Field(..., min_length=3, max_length=2000)
    original_ceo_request: str = Field(..., min_length=3, max_length=4000)
    department_slug: str
    assigned_agent_slug: str
    priority: MissionPriority = "normal"
    expected_result: str = Field(default="", max_length=2000)
    expected_deliverables: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    requires_ceo_approval: bool = False
    approval_reason: str | None = Field(default=None, max_length=1000)
    constraints: list[str] = Field(default_factory=list)
    complexity: str | None = Field(default=None, max_length=32)
    estimated_effort: str | None = Field(default=None, max_length=64)
    required_competencies: list[str] = Field(default_factory=list)
    due_at: datetime | None = None
    parent_mission_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    depends_on_mission_ids: list[uuid.UUID] = Field(default_factory=list)


class MissionTransitionRequest(BaseModel):
    target_status: MissionStatus
    note: str = Field(default="", max_length=2000)
    execution_summary: str | None = Field(default=None, max_length=4000)
    execution_error: str | None = Field(default=None, max_length=2000)
    deliverable_refs: list[DeliverableRef] | None = None
    ceo_approved: bool = False
    reopen: bool = False


class MissionDelegateRequest(BaseModel):
    department_slug: str
    assigned_agent_slug: str
    note: str = Field(default="", max_length=1000)
    due_at: datetime | None = None
    expected_result: str | None = Field(default=None, max_length=2000)


class MissionLogCreateRequest(BaseModel):
    entry_type: Literal["comment", "progress", "report", "error"] = "progress"
    message: str = Field(..., min_length=2, max_length=3000)
    deliverable_ref: DeliverableRef | None = None


class MissionDependencyAddRequest(BaseModel):
    depends_on_mission_id: uuid.UUID


class ConversationDetailResponse(BaseModel):
    conversation: ConversationSummary
    messages: list[ConversationMessageItem]
    missions: list[MissionSummary]
