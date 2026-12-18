"""Phase 4.1 Antigravity runtime_sessions persistence table.

Revision ID: 20261218_0004
Revises: 20261218_0003
Create Date: 20261218 22:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261218_0004"
down_revision: str | None = "20261218_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "runtime_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("mission_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("started_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("runtime_name", sa.String(length=120), nullable=False),
        sa.Column("adapter_kind", sa.String(length=32), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("binary_path", sa.String(length=255), nullable=True),
        sa.Column("external_session_id", sa.String(length=128), nullable=True),
        sa.Column("agent_slug", sa.String(length=64), nullable=False),
        sa.Column("workspace_path", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("sandbox_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "tool_permission_mode",
            sa.String(length=32),
            nullable=False,
            server_default="strict",
        ),
        sa.Column("observed_permission_mode", sa.String(length=64), nullable=True),
        sa.Column(
            "usage_stats",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("result_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_runtime_sessions_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["mission_id"],
            ["missions.id"],
            name=op.f("fk_runtime_sessions_mission_id_missions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organization.id"],
            name=op.f("fk_runtime_sessions_organization_id_organization"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["started_by_user_id"],
            ["users.id"],
            name=op.f("fk_runtime_sessions_started_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runtime_sessions")),
    )
    op.create_index(
        op.f("ix_runtime_sessions_adapter_kind"),
        "runtime_sessions",
        ["adapter_kind"],
        unique=False,
    )
    op.create_index(
        op.f("ix_runtime_sessions_agent_slug"),
        "runtime_sessions",
        ["agent_slug"],
        unique=False,
    )
    op.create_index(
        op.f("ix_runtime_sessions_conversation_id"),
        "runtime_sessions",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_runtime_sessions_external_session_id"),
        "runtime_sessions",
        ["external_session_id"],
        unique=False,
    )
    op.create_index(
        "ix_runtime_sessions_mission_created",
        "runtime_sessions",
        ["mission_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_runtime_sessions_organization_id"),
        "runtime_sessions",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_runtime_sessions_status"),
        "runtime_sessions",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_runtime_sessions_status_created",
        "runtime_sessions",
        ["status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_runtime_sessions_status_created", table_name="runtime_sessions")
    op.drop_index(op.f("ix_runtime_sessions_status"), table_name="runtime_sessions")
    op.drop_index(op.f("ix_runtime_sessions_organization_id"), table_name="runtime_sessions")
    op.drop_index("ix_runtime_sessions_mission_created", table_name="runtime_sessions")
    op.drop_index(
        op.f("ix_runtime_sessions_external_session_id"), table_name="runtime_sessions"
    )
    op.drop_index(op.f("ix_runtime_sessions_conversation_id"), table_name="runtime_sessions")
    op.drop_index(op.f("ix_runtime_sessions_agent_slug"), table_name="runtime_sessions")
    op.drop_index(op.f("ix_runtime_sessions_adapter_kind"), table_name="runtime_sessions")
    op.drop_table("runtime_sessions")
