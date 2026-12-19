"""Phase 4.5 atomic PostgreSQL AI budget accounts and reservations ledger.

Revision ID: 20261219_0008
Revises: 20261219_0007
Create Date: 20261219 07:35:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261219_0008"
down_revision: str | None = "20261219_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_budget_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("period_month", sa.String(length=7), nullable=False),
        sa.Column("spent_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("reserved_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("spent_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("reserved_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("calls_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unknown_cost_calls", sa.Integer(), nullable=False, server_default="0"),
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
            ["organization_id"],
            ["organization.id"],
            name=op.f("fk_ai_budget_accounts_organization_id_organization"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_budget_accounts")),
        sa.UniqueConstraint(
            "organization_id",
            "period_month",
            name="uq_ai_budget_accounts_org_period",
        ),
    )
    op.create_index(
        "ix_ai_budget_accounts_org_period",
        "ai_budget_accounts",
        ["organization_id", "period_month"],
        unique=False,
    )

    op.create_table(
        "ai_budget_reservations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("period_month", sa.String(length=7), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("draft_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("provider_name", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="RESERVED"),
        sa.Column("reserved_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("actual_usd", sa.Float(), nullable=True),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("actual_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "cost_status", sa.String(length=24), nullable=False, server_default="unavailable"
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=False, server_default=""),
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
            name=op.f("fk_ai_budget_reservations_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["draft_id"],
            ["awa_plan_drafts.id"],
            name=op.f("fk_ai_budget_reservations_draft_id_awa_plan_drafts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organization.id"],
            name=op.f("fk_ai_budget_reservations_organization_id_organization"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_ai_budget_reservations_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_budget_reservations")),
    )
    op.create_index(
        op.f("ix_ai_budget_reservations_organization_id"),
        "ai_budget_reservations",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_ai_budget_reservations_org_period_status",
        "ai_budget_reservations",
        ["organization_id", "period_month", "status"],
        unique=False,
    )
    op.create_index(
        "ix_ai_budget_reservations_expires_at",
        "ai_budget_reservations",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_ai_budget_reservations_expires_at", table_name="ai_budget_reservations")
    op.drop_index(
        "ix_ai_budget_reservations_org_period_status", table_name="ai_budget_reservations"
    )
    op.drop_index(
        op.f("ix_ai_budget_reservations_organization_id"),
        table_name="ai_budget_reservations",
    )
    op.drop_table("ai_budget_reservations")
    op.drop_index("ix_ai_budget_accounts_org_period", table_name="ai_budget_accounts")
    op.drop_table("ai_budget_accounts")
