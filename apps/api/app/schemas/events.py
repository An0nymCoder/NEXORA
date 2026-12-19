from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

NexoraEventType = Literal[
    "organization.updated",
    "department.updated",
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
    "awa.draft_approved",
    "awa.draft_rejected",
    "awa.conversation_turn",
]


class EventEnvelope(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sequence_id: int
    type: NexoraEventType
    aggregate_type: str
    aggregate_id: str
    actor_id: str | None
    correlation_id: str | None
    payload: dict[str, Any]
    created_at: datetime


class EventListResponse(BaseModel):
    items: list[EventEnvelope]
    last_sequence_id: int
