from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class RuntimeSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted record of a governed runtime session (Antigravity CLI or FakeAgentRuntime)."""

    __tablename__ = "runtime_sessions"
    __table_args__ = (
        Index("ix_runtime_sessions_status_created", "status", "created_at"),
        Index("ix_runtime_sessions_mission_created", "mission_id", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organization.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    mission_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("missions.id", ondelete="SET NULL"),
        nullable=True,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    started_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    runtime_name: Mapped[str] = mapped_column(String(120), nullable=False)
    adapter_kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    binary_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    external_session_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    agent_slug: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    workspace_path: Mapped[str] = mapped_column(String(500), nullable=False)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    sandbox_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    tool_permission_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="strict")
    observed_permission_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)

    usage_stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    result_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    lifecycle_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="CREATED", index=True
    )
    process_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resource_limits: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    resource_usage: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    restart_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    termination_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
