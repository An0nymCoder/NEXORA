from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    initial_message: str | None = Field(default=None, min_length=1, max_length=4000)


class ConversationMessageCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class DispatchPlanRequest(BaseModel):
    message_id: uuid.UUID


class ConversationMessageItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    sender_type: str
    sender_user_id: uuid.UUID | None
    sender_agent_id: uuid.UUID | None
    content: str
    structured_payload: dict[str, Any]
    correlation_id: str | None
    created_at: datetime


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    status: str
    context_summary: str
    message_count: int = 0
    mission_count: int = 0
    created_at: datetime
    updated_at: datetime


class ConversationReportResponse(BaseModel):
    conversation_id: uuid.UUID
    generated_at: datetime
    total_missions: int
    counts_by_status: dict[str, int]
    awaiting_ceo_approval: list[dict[str, Any]]
    completed_summaries: list[dict[str, Any]]
    blocked_or_failed: list[dict[str, Any]]
    factual_summary: str
