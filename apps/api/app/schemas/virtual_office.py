from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

VirtualAgentVisualState = Literal[
    "AVAILABLE",
    "PLANNING",
    "WORKING",
    "COLLABORATING",
    "WAITING",
    "PAUSED",
    "COMPLETED",
    "FAILED",
    "OFFLINE",
    "DISABLED",
]

VirtualRoomType = Literal[
    "ceo_office",
    "awa_office",
    "department",
    "collaboration_hub",
    "meeting_room",
    "operations_center",
    "rd_lab",
]


class VirtualPosition3D(BaseModel):
    x: float
    y: float
    z: float


class VirtualSize3D(BaseModel):
    w: float
    h: float
    d: float


class VirtualSpaceConfig(BaseModel):
    id: str
    name: str
    floor: int
    room_type: VirtualRoomType
    department_slug: str | None = None
    lead_slug: str | None = None
    position: VirtualPosition3D
    size: VirtualSize3D
    accent_color: str
    description: str
    sub_spaces: list[str] = Field(default_factory=list)


class VirtualAgentRepresentation(BaseModel):
    id: uuid.UUID
    slug: str
    display_name: str
    role_title: str
    description: str
    department_id: uuid.UUID
    department_slug: str
    department_name: str
    phase: int
    is_lead: bool
    is_enabled: bool
    is_executable: bool
    backend_status: str
    declared_availability: str
    visual_state: VirtualAgentVisualState
    state_reason: str
    assigned_room_id: str
    skills: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    current_mission_id: uuid.UUID | None = None
    current_mission_title: str | None = None
    current_mission_status: str | None = None
    active_assignments: int = 0
    pending_collaborations: int = 0
    recent_history: list[dict[str, Any]] = Field(default_factory=list)


class VirtualDepartmentSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str | None = None
    mission: str | None = None
    color_hex: str
    is_operational: bool
    lead_agent_id: uuid.UUID | None = None
    lead_slug: str | None = None
    lead_name: str | None = None
    room_id: str
    agents_total: int = 0
    agents_enabled: int = 0
    agents_disabled: int = 0
    missions_total: int = 0
    missions_active: int = 0
    deliverables_count: int = 0


class VirtualMeetingRoom(BaseModel):
    room_id: str
    name: str
    floor: int
    status: Literal["occupied", "available"]
    collaboration_id: uuid.UUID | None = None
    mission_id: uuid.UUID | None = None
    mission_title: str | None = None
    participants: list[str] = Field(default_factory=list)
    topic: str | None = None
    updated_at: datetime | None = None


class VirtualOrganizationSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    vision: str | None = None


class VirtualSupervisionSnapshot(BaseModel):
    missions_total: int = 0
    missions_by_status: dict[str, int] = Field(default_factory=dict)
    missions_awaiting_execution_auth: int = 0
    pending_collaborations: int = 0
    pending_governance_requests: int = 0
    runtime_sessions_active: int = 0
    outbox_pending_count: int = 0
    outbox_failed_count: int = 0
    budget_spent_usd: float = 0.0
    budget_limit_usd: float = 0.0
    enabled_leads: int = 0
    disabled_specialists: int = 0


class VirtualOfficeOverview(BaseModel):
    organization: VirtualOrganizationSummary
    phase6_execution_locked: bool = True
    runtime_enabled: bool = False
    planning_enabled: bool = False
    skills_script_execution_enabled: bool = False
    spaces: list[VirtualSpaceConfig] = Field(default_factory=list)
    departments: list[VirtualDepartmentSummary] = Field(default_factory=list)
    agents: list[VirtualAgentRepresentation] = Field(default_factory=list)
    meeting_rooms: list[VirtualMeetingRoom] = Field(default_factory=list)
    supervision: VirtualSupervisionSnapshot
    counts_by_visual_state: dict[str, int] = Field(default_factory=dict)
    recent_events: list[dict[str, Any]] = Field(default_factory=list)
    awa_summary: dict[str, Any] = Field(default_factory=dict)


class VirtualAgentDetail(BaseModel):
    agent: VirtualAgentRepresentation
    current_mission: dict[str, Any] | None = None
    deliverables: list[dict[str, Any]] = Field(default_factory=list)
    communications: list[dict[str, Any]] = Field(default_factory=list)
    collaborations: list[dict[str, Any]] = Field(default_factory=list)
    history: list[dict[str, Any]] = Field(default_factory=list)


class VirtualOfficeActivityResponse(BaseModel):
    events: list[dict[str, Any]] = Field(default_factory=list)
    collaborations: list[dict[str, Any]] = Field(default_factory=list)
    deliverables: list[dict[str, Any]] = Field(default_factory=list)
    outbox_pending_count: int = 0
    outbox_failed_count: int = 0


class VirtualAgentMessageCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class VirtualAgentMessageItem(BaseModel):
    id: uuid.UUID
    sender_type: str
    content: str
    structured_payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class VirtualAgentThreadResponse(BaseModel):
    conversation_id: uuid.UUID | None = None
    agent_id: uuid.UUID
    agent_slug: str
    agent_name: str
    is_enabled: bool
    is_executable: bool
    llm_enabled: bool
    runtime_enabled: bool
    ollama_enabled: bool = False
    ollama_model: str | None = None
    mode: str
    messages: list[VirtualAgentMessageItem] = Field(default_factory=list)
