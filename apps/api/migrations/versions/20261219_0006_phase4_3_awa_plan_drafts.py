"""Phase 4.3 Awa plan drafts persistence table.

Revision ID: 20261219_0006
Revises: 20261218_0005
Create Date: 20261219 06:15:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261219_0006"
down_revision: str | None = "20261218_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "awa_plan_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_message_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("ceo_request", sa.Text(), nullable=False),
        sa.Column("conversation_context", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="PENDING_CEO_APPROVAL",
        ),
        sa.Column(
            "request_assessment",
            sa.String(length=32),
            nullable=False,
            server_default="valid",
        ),
        sa.Column(
            "planner_mode",
            sa.String(length=32),
            nullable=False,
            server_default="structured_planner",
        ),
        sa.Column("ai_gateway_connected", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("runtime_used", sa.String(length=120), nullable=True),
        sa.Column(
            "tool_permission_policy",
            sa.String(length=32),
            nullable=False,
            server_default="strict",
        ),
        sa.Column("auto_execution_enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column(
            "overall_complexity",
            sa.String(length=24),
            nullable=False,
            server_default="medium",
        ),
        sa.Column(
            "targeted_departments",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "objectives",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "constraints",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "deliverables",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "missing_information",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "clarification_questions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "sensitive_actions_detected",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "required_competencies",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "selected_approved_skills",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "skill_gaps",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "analysis_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_mission_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("review_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["source_message_id"], ["conversation_messages.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_awa_plan_drafts_organization_id", "awa_plan_drafts", ["organization_id"]
    )
    op.create_index(
        "ix_awa_plan_drafts_conversation_id", "awa_plan_drafts", ["conversation_id"]
    )
    op.create_index(
        "ix_awa_plan_drafts_created_by_user_id", "awa_plan_drafts", ["created_by_user_id"]
    )
    op.create_index("ix_awa_plan_drafts_status", "awa_plan_drafts", ["status"])
    op.create_index(
        "ix_awa_plan_drafts_org_status", "awa_plan_drafts", ["organization_id", "status"]
    )
    op.create_index(
        "ix_awa_plan_drafts_created", "awa_plan_drafts", ["organization_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_awa_plan_drafts_created", table_name="awa_plan_drafts")
    op.drop_index("ix_awa_plan_drafts_org_status", table_name="awa_plan_drafts")
    op.drop_index("ix_awa_plan_drafts_status", table_name="awa_plan_drafts")
    op.drop_index("ix_awa_plan_drafts_created_by_user_id", table_name="awa_plan_drafts")
    op.drop_index("ix_awa_plan_drafts_conversation_id", table_name="awa_plan_drafts")
    op.drop_index("ix_awa_plan_drafts_organization_id", table_name="awa_plan_drafts")
    op.drop_table("awa_plan_drafts")
