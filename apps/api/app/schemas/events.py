from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

NexoraEventType = Literal[
    "organization.updated",
    "department.updated",
    "department.deleted",
    "agent.updated",
    "agent.status_changed",
    "audit.created",
    "system.health_changed",
    "conversation.message_created",
    "mission.created",
    "mission.updated",
    "mission.status_changed",
    "mission.delegated",
    "mission.report_generated",
    "runtime.session_started",
    "runtime.progress",
    "runtime.tool_requested",
    "runtime.permission_required",
    "runtime.error",
    "runtime.session_completed",
    "runtime.session_interrupted",
    "skill.discovered",
    "skill.imported",
    "skill.analyzed",
    "skill.status_changed",
    "skill.distributed",
    "awa.plan_created",
    "awa.plan_dispatched",
    "awa.draft_updated",
    "awa.draft_approved",
    "awa.draft_rejected",
    "awa.conversation_turn",
    "orchestration.created",
    "orchestration.updated",
    "task.assigned",
    "task.assignment_cancelled",
    "task.reassigned",
    "task.ready",
    "task.blocked",
    "collaboration.requested",
    "collaboration.accepted",
    "collaboration.rejected",
    "collaboration.completed",
    "collaboration.cancelled",
    "collaboration.closed",
    "agent.message.created",
    "agent.message.archived",
    "message.sent",
    "message.received",
    "deliverable.registered",
    "deliverable.validated",
    "deliverable.rejected",
    "execution.authorized",
    "workflow.created",
    "workflow.transitioned",
    "workflow.blocked",
    "governance.approval_required",
    "governance.approved",
    "governance.rejected",
    "mission.cancelled",
]


class EventEnvelope(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sequence_id: int
    type: NexoraEventType
    aggregate_type: str
    aggregate_id: str
    organization_id: uuid.UUID | None = None
    actor_id: str | None
    correlation_id: str | None
    payload: dict[str, Any]
    created_at: datetime


class EventListResponse(BaseModel):
    items: list[EventEnvelope]
    last_sequence_id: int


class OutboxEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    sequence_id: int
    organization_id: uuid.UUID | None = None
    channel: str
    idempotency_key: str
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: datetime
    last_error: str | None = None
    published_at: datetime | None = None
    failed_at: datetime | None = None
    created_at: datetime


class OutboxMetricsResponse(BaseModel):
    pending_count: int
    published_count: int
    failed_count: int
    oldest_pending_age_seconds: float
    counters: dict[str, Any]


class OutboxPendingResponse(BaseModel):
    items: list[OutboxEntryRead]


class OutboxRequeueResponse(BaseModel):
    requeued: bool
    entry: OutboxEntryRead
