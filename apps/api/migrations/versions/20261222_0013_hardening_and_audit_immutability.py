"""Hardening: audit immutability/org scope, agent tools, exact budget numeric, agent_skills.

Revision ID: 20261222_0013
Revises: 20261220_0012
Create Date: 2026-12-22 20:15:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261222_0013"
down_revision: str | None = "20261220_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Agent.allowed_tools
    op.add_column(
        "agents",
        sa.Column(
            "allowed_tools",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )

    # 2. AuditLog.organization_id + row-level append-only immutability trigger
    op.add_column(
        "audit_logs",
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_audit_logs_organization_id_organization",
        "audit_logs",
        "organization",
        ["organization_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_audit_logs_organization_id"),
        "audit_logs",
        ["organization_id"],
        unique=False,
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_audit_logs_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only and immutable';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_logs_immutable
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION prevent_audit_logs_mutation();
        """
    )

    # 3. AiBudgetAccount: exact Numeric(12, 6) + granular token counters
    op.alter_column(
        "ai_budget_accounts",
        "spent_usd",
        existing_type=sa.Float(),
        type_=sa.Numeric(precision=12, scale=6),
        existing_nullable=False,
        postgresql_using="spent_usd::numeric(12,6)",
    )
    op.alter_column(
        "ai_budget_accounts",
        "reserved_usd",
        existing_type=sa.Float(),
        type_=sa.Numeric(precision=12, scale=6),
        existing_nullable=False,
        postgresql_using="reserved_usd::numeric(12,6)",
    )
    op.add_column(
        "ai_budget_accounts",
        sa.Column("input_tokens", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "ai_budget_accounts",
        sa.Column("output_tokens", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "ai_budget_accounts",
        sa.Column("thinking_tokens", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "ai_budget_accounts",
        sa.Column("cache_read_tokens", sa.BigInteger(), nullable=False, server_default="0"),
    )

    # 4. AiBudgetReservation: exact Numeric(12, 6) + granular token counters
    op.alter_column(
        "ai_budget_reservations",
        "reserved_usd",
        existing_type=sa.Float(),
        type_=sa.Numeric(precision=12, scale=6),
        existing_nullable=False,
        postgresql_using="reserved_usd::numeric(12,6)",
    )
    op.alter_column(
        "ai_budget_reservations",
        "actual_usd",
        existing_type=sa.Float(),
        type_=sa.Numeric(precision=12, scale=6),
        existing_nullable=True,
        postgresql_using="actual_usd::numeric(12,6)",
    )
    op.add_column(
        "ai_budget_reservations",
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "ai_budget_reservations",
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "ai_budget_reservations",
        sa.Column("thinking_tokens", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "ai_budget_reservations",
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False, server_default="0"),
    )

    # 5. Widen skill_executions.skill_slug from 128 -> 140 (matching skills.slug)
    op.alter_column(
        "skill_executions",
        "skill_slug",
        existing_type=sa.String(length=128),
        type_=sa.String(length=140),
        existing_nullable=False,
    )

    # 6. Drop redundant duplicate indexes
    op.drop_index(
        "ix_ai_budget_accounts_org_period", table_name="ai_budget_accounts", if_exists=True
    )
    op.drop_index("ix_resource_locks_mission", table_name="resource_locks", if_exists=True)
    op.drop_index("ix_event_outbox_event_id", table_name="event_outbox", if_exists=True)

    # 7. Create normalized agent_skills join table
    op.create_table(
        "agent_skills",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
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
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id", "skill_id", name="uq_agent_skills_agent_skill"),
    )
    op.create_index(
        op.f("ix_agent_skills_organization_id"),
        "agent_skills",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_skills_agent_id"),
        "agent_skills",
        ["agent_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_skills_skill_id"),
        "agent_skills",
        ["skill_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_skills_org_agent",
        "agent_skills",
        ["organization_id", "agent_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_agent_skills_org_agent", table_name="agent_skills")
    op.drop_index(op.f("ix_agent_skills_skill_id"), table_name="agent_skills")
    op.drop_index(op.f("ix_agent_skills_agent_id"), table_name="agent_skills")
    op.drop_index(op.f("ix_agent_skills_organization_id"), table_name="agent_skills")
    op.drop_table("agent_skills")

    op.create_index("ix_event_outbox_event_id", "event_outbox", ["event_id"], unique=True)
    op.create_index("ix_resource_locks_mission", "resource_locks", ["mission_id"], unique=False)
    op.create_index(
        "ix_ai_budget_accounts_org_period",
        "ai_budget_accounts",
        ["organization_id", "period_month"],
        unique=False,
    )

    op.alter_column(
        "skill_executions",
        "skill_slug",
        existing_type=sa.String(length=140),
        type_=sa.String(length=128),
        existing_nullable=False,
    )

    op.drop_column("ai_budget_reservations", "cache_read_tokens")
    op.drop_column("ai_budget_reservations", "thinking_tokens")
    op.drop_column("ai_budget_reservations", "output_tokens")
    op.drop_column("ai_budget_reservations", "input_tokens")
    op.alter_column(
        "ai_budget_reservations",
        "actual_usd",
        existing_type=sa.Numeric(precision=12, scale=6),
        type_=sa.Float(),
        existing_nullable=True,
        postgresql_using="actual_usd::double precision",
    )
    op.alter_column(
        "ai_budget_reservations",
        "reserved_usd",
        existing_type=sa.Numeric(precision=12, scale=6),
        type_=sa.Float(),
        existing_nullable=False,
        postgresql_using="reserved_usd::double precision",
    )

    op.drop_column("ai_budget_accounts", "cache_read_tokens")
    op.drop_column("ai_budget_accounts", "thinking_tokens")
    op.drop_column("ai_budget_accounts", "output_tokens")
    op.drop_column("ai_budget_accounts", "input_tokens")
    op.alter_column(
        "ai_budget_accounts",
        "reserved_usd",
        existing_type=sa.Numeric(precision=12, scale=6),
        type_=sa.Float(),
        existing_nullable=False,
        postgresql_using="reserved_usd::double precision",
    )
    op.alter_column(
        "ai_budget_accounts",
        "spent_usd",
        existing_type=sa.Numeric(precision=12, scale=6),
        type_=sa.Float(),
        existing_nullable=False,
        postgresql_using="spent_usd::double precision",
    )

    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_logs_mutation();")
    op.drop_index(op.f("ix_audit_logs_organization_id"), table_name="audit_logs")
    op.drop_constraint(
        "fk_audit_logs_organization_id_organization", "audit_logs", type_="foreignkey"
    )
    op.drop_column("audit_logs", "organization_id")

    op.drop_column("agents", "allowed_tools")
