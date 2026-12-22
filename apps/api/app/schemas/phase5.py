from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.phase5.constants import (
    COLLABORATION_STATUSES,
    GOVERNANCE_REQUEST_TYPES,
    MESSAGE_TYPES,
    PHASE5_TASK_STATUSES,
    PREPARATION_TASK_STATUSES,
)
from app.schemas.events import EventEnvelope

OrchestrationStrategy = Literal["dependency_wave"]
MessageTypeLiteral = Literal[
    "INFORMATION_REQUEST",
    "INFORMATION_RESPONSE",
    "COLLABORATION_REQUEST",
    "COLLABORATION_RESPONSE",
    "TASK_NOTIFICATION",
    "DEPENDENCY_NOTIFICATION",
    "DELIVERABLE_HANDOFF",
    "BLOCKER_REPORT",
    "PROGRESS_REPORT",
    "APPROVAL_REQUEST",
    "APPROVAL_RESPONSE",
    "SYSTEM_NOTIFICATION",
]
CollaborationDecision = Literal["accept", "reject"]
GovernanceDecision = Literal["approve", "reject"]
PreparationStatusLiteral = Literal[
    "PENDING_ASSIGNMENT",
    "ASSIGNED",
    "BLOCKED",
    "READY",
    "AWAITING_APPROVAL",
    "CANCELLED",
]


class OrchestrationCreateRequest(BaseModel):
    mission_id: uuid.UUID
    strategy: OrchestrationStrategy = "dependency_wave"
    idempotency_key: str | None = Field(default=None, max_length=128)


class OrchestrationTaskItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    orchestration_id: uuid.UUID
    mission_id: uuid.UUID
    mission_title: str
    mission_status: str
    mission_priority: str
    status: str
    previous_status: str | None
    assigned_agent_id: uuid.UUID | None
    assigned_agent_slug: str | None
    assigned_agent_name: str | None
    wave: int
    is_parallel: bool
    dependency_ids: list[str]
    external_dependency_ids: list[str]
    blocked_reason: str
    requires_ceo_approval: bool
    ready_at: datetime | None
    prepared_at: datetime | None


class OrchestrationSummary(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    mission_id: uuid.UUID
    mission_title: str
    mission_status: str
    status: str
    strategy: str
    idempotency_key: str | None
    created_by_user_id: uuid.UUID | None
    task_count: int
    ready_count: int
    blocked_count: int
    pending_assignment_count: int
    awaiting_approval_count: int
    completed_count: int
    cancelled_count: int
    failed_count: int
    workflow_instance_id: uuid.UUID | None = None
    idempotent_replay: bool = False
    last_evaluated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class OrchestrationDetail(OrchestrationSummary):
    tasks: list[OrchestrationTaskItem] = Field(default_factory=list)


class OrchestrationListResponse(BaseModel):
    items: list[OrchestrationSummary]
    total: int
    page: int
    page_size: int


class TaskAssignmentItem(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    mission_id: uuid.UUID
    mission_title: str
    orchestration_task_id: uuid.UUID | None
    agent_id: uuid.UUID
    agent_slug: str
    agent_name: str
    department_id: uuid.UUID
    department_slug: str
    status: str
    reason: str
    assigned_by_user_id: uuid.UUID | None
    assigned_by_agent_id: uuid.UUID | None
    idempotency_key: str | None
    created_at: datetime
    ended_at: datetime | None


class AssignmentCreateRequest(BaseModel):
    mission_id: uuid.UUID
    agent_slug: str = Field(..., min_length=2, max_length=64)
    reason: str = Field(default="Attribution de mission.", max_length=2000)
    ceo_approved: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


class AssignmentReassignRequest(BaseModel):
    agent_slug: str = Field(..., min_length=2, max_length=64)
    reason: str = Field(..., min_length=2, max_length=2000)
    ceo_approved: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


class AssignmentCancelRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=2000)


class AssignmentListResponse(BaseModel):
    items: list[TaskAssignmentItem]
    total: int
    page: int
    page_size: int


class MessageCreateRequest(BaseModel):
    mission_id: uuid.UUID
    subtask_id: uuid.UUID | None = None
    sender_agent_slug: str | None = Field(default=None, max_length=64)
    recipient_agent_slug: str | None = Field(default=None, max_length=64)
    recipient_user_id: uuid.UUID | None = None
    message_type: MessageTypeLiteral
    content: str = Field(..., min_length=1, max_length=8000)
    structured_payload: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str | None = Field(default=None, max_length=64)
    reply_to_message_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("message_type")
    @classmethod
    def validate_message_type(cls, value: str) -> str:
        if value not in MESSAGE_TYPES:
            raise ValueError("Type de message interdit.")
        return value


class AgentMessageItem(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    mission_id: uuid.UUID
    subtask_id: uuid.UUID | None
    sender_agent_id: uuid.UUID | None
    sender_agent_slug: str | None
    sender_user_id: uuid.UUID | None
    recipient_agent_id: uuid.UUID | None
    recipient_agent_slug: str | None
    recipient_user_id: uuid.UUID | None
    message_type: str
    content: str
    structured_payload: dict[str, Any]
    status: str
    thread_key: str
    correlation_id: str | None
    reply_to_message_id: uuid.UUID | None
    read_at: datetime | None
    idempotency_key: str | None
    created_at: datetime


class MessageListResponse(BaseModel):
    items: list[AgentMessageItem]
    total: int
    page: int
    page_size: int
    unread_count: int


class ConversationSummary(BaseModel):
    thread_key: str
    mission_id: uuid.UUID | None
    message_count: int
    last_message_at: datetime
    unread_count: int
    last_message: AgentMessageItem | None = None


class ConversationListResponse(BaseModel):
    items: list[ConversationSummary]
    total: int


class MessageReadResponse(BaseModel):
    message: AgentMessageItem
    marked_read: bool


class CollaborationCreateRequest(BaseModel):
    mission_id: uuid.UUID
    requester_agent_slug: str = Field(..., min_length=2, max_length=64)
    target_agent_slug: str = Field(..., min_length=2, max_length=64)
    scope: str = Field(..., min_length=3, max_length=4000)
    requires_ceo_approval: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


class CollaborationRespondRequest(BaseModel):
    decision: CollaborationDecision
    reason: str = Field(..., min_length=2, max_length=2000)


class CollaborationRequestItem(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    mission_id: uuid.UUID
    mission_title: str
    requester_agent_id: uuid.UUID
    requester_agent_slug: str
    requester_agent_name: str
    target_agent_id: uuid.UUID
    target_agent_slug: str
    target_agent_name: str
    request_message_id: uuid.UUID | None
    response_message_id: uuid.UUID | None
    status: str
    approval_status: str
    requires_ceo_approval: bool
    scope: str
    requested_by_user_id: uuid.UUID | None
    decided_by_user_id: uuid.UUID | None
    decision_reason: str
    governance_request_id: uuid.UUID | None = None
    responded_at: datetime | None
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CollaborationListResponse(BaseModel):
    items: list[CollaborationRequestItem]
    total: int
    page: int
    page_size: int


class WorkflowStepItem(BaseModel):
    id: uuid.UUID
    workflow_instance_id: uuid.UUID
    mission_id: uuid.UUID
    mission_title: str
    orchestration_task_id: uuid.UUID | None
    step_key: str
    sequence: int
    wave: int
    is_parallel: bool
    status: str
    depends_on_step_ids: list[str]
    assigned_agent_slug: str | None


class WorkflowTransitionItem(BaseModel):
    id: uuid.UUID
    workflow_instance_id: uuid.UUID
    workflow_step_id: uuid.UUID | None
    from_status: str
    to_status: str
    trigger: str
    reason: str
    actor_user_id: uuid.UUID | None
    idempotency_key: str | None
    details: dict[str, Any]
    created_at: datetime


class WorkflowSummary(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    definition_id: uuid.UUID
    mission_id: uuid.UUID
    mission_title: str
    orchestration_id: uuid.UUID
    name: str
    strategy: str
    version: int
    status: str
    current_wave: int
    step_count: int
    ready_steps: int
    blocked_steps: int
    created_at: datetime
    updated_at: datetime


class WorkflowDetail(WorkflowSummary):
    steps: list[WorkflowStepItem] = Field(default_factory=list)
    transitions: list[WorkflowTransitionItem] = Field(default_factory=list)


class WorkflowListResponse(BaseModel):
    items: list[WorkflowSummary]
    total: int
    page: int
    page_size: int


class WorkflowStepTransitionRequest(BaseModel):
    # Left as a free string on purpose: execution states are rejected server-side with an
    # explicit Phase 5 governance error (409) instead of a generic payload validation error.
    target_status: str = Field(..., min_length=2, max_length=48)
    reason: str = Field(default="Transition de préparation validée.", max_length=2000)
    idempotency_key: str | None = Field(default=None, max_length=128)


class WorkflowStepTransitionResponse(BaseModel):
    workflow: WorkflowDetail
    transition: WorkflowTransitionItem


class GovernanceDecisionRequest(BaseModel):
    decision: GovernanceDecision
    reason: str = Field(..., min_length=2, max_length=2000)


class MissionActionRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=2000)


class GovernanceRequestItem(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    mission_id: uuid.UUID | None
    mission_title: str | None
    collaboration_request_id: uuid.UUID | None
    request_type: str
    status: str
    requested_by_user_id: uuid.UUID | None
    requested_by_agent_id: uuid.UUID | None
    decided_by_user_id: uuid.UUID | None
    payload: dict[str, Any]
    reason: str
    decision_reason: str
    idempotency_key: str | None
    decided_at: datetime | None
    created_at: datetime
    updated_at: datetime


class GovernanceListResponse(BaseModel):
    items: list[GovernanceRequestItem]
    total: int
    page: int
    page_size: int
    counts_by_status: dict[str, int]


class GovernanceDecisionResponse(BaseModel):
    request: GovernanceRequestItem
    collaboration_status: str | None = None


class MissionActionResponse(BaseModel):
    mission_id: uuid.UUID
    previous_status: str
    new_status: str
    governance_request: GovernanceRequestItem | None = None


class SupervisionOverview(BaseModel):
    organization_id: uuid.UUID
    missions_total: int
    missions_by_status: dict[str, int]
    missions_preparing: int
    missions_awaiting_validation: int
    missions_blocked: int
    missions_ready_for_execution: int
    orchestrations_total: int
    orchestrations_by_status: dict[str, int]
    workflows_total: int
    workflows_by_status: dict[str, int]
    active_assignments: int
    enabled_leads: int
    disabled_specialists: int
    pending_collaborations: int
    pending_governance_requests: int
    phase6_execution_locked: bool = True
    missions_awaiting_execution_auth: int = 0
    runtime_sessions_active: int = 0
    outbox_pending_count: int = 0
    outbox_failed_count: int = 0
    budget_spent_usd: float = 0.0
    budget_limit_usd: float = 0.0
    recent_events: list[EventEnvelope] = Field(default_factory=list)
    counts_by_status_meta: dict[str, Any] = Field(default_factory=dict)


class AgentSupervisionItem(BaseModel):
    id: uuid.UUID
    slug: str
    display_name: str
    role_title: str
    department_id: uuid.UUID
    department_slug: str
    department_name: str
    is_lead: bool
    is_enabled: bool
    phase: int
    declared_availability: str
    responsibilities: list[str]
    assigned_missions_count: int
    active_assignments_count: int
    pending_incoming_requests: int
    unread_messages_count: int
    recent_activity: list[dict[str, Any]] = Field(default_factory=list)


class SupervisionAgentsResponse(BaseModel):
    active_leads: list[AgentSupervisionItem]
    disabled_specialists_count: int
    disabled_specialists_enabled_count: int
    note: str


class Phase5ValidationInfo(BaseModel):
    """Explicit documentation of accepted enum values for clients."""

    phase5_task_statuses: list[str] = Field(default_factory=lambda: list(PHASE5_TASK_STATUSES))
    preparation_task_statuses: list[str] = Field(
        default_factory=lambda: list(PREPARATION_TASK_STATUSES)
    )
    message_types: list[str] = Field(default_factory=lambda: list(MESSAGE_TYPES))
    collaboration_statuses: list[str] = Field(
        default_factory=lambda: list(COLLABORATION_STATUSES)
    )
    governance_request_types: list[str] = Field(
        default_factory=lambda: list(GOVERNANCE_REQUEST_TYPES)
    )
