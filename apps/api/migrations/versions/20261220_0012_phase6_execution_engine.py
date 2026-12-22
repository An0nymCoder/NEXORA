"""Add Phase 6 execution engine, deliverables, skill executions, resource locks & runtime fields.

Revision ID: 20261220_0012
Revises: 20261220_0011
Create Date: 2026-12-20 15:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261220_0012"
down_revision: str | None = "20261220_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. RuntimeSession Phase 6.1 lifecycle & resource columns
    op.add_column(
        "runtime_sessions",
        sa.Column(
            "lifecycle_state", sa.String(length=32), nullable=False, server_default="CREATED"
        ),
    )
    op.add_column("runtime_sessions", sa.Column("process_pid", sa.Integer(), nullable=True))
    op.add_column(
        "runtime_sessions",
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "runtime_sessions",
        sa.Column(
            "resource_limits",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
    )
    op.add_column(
        "runtime_sessions",
        sa.Column(
            "resource_usage",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
    )
    op.add_column(
        "runtime_sessions",
        sa.Column("restart_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("runtime_sessions", sa.Column("termination_reason", sa.Text(), nullable=True))
    op.create_index(
        op.f("ix_runtime_sessions_lifecycle_state"),
        "runtime_sessions",
        ["lifecycle_state"],
        unique=False,
    )

    # 2. Mission Phase 6.2 plan versioning & approval binding columns
    op.add_column(
        "missions",
        sa.Column("plan_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("missions", sa.Column("plan_checksum", sa.String(length=64), nullable=True))
    op.add_column(
        "missions",
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "missions",
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "missions", sa.Column("approval_invalidated_reason", sa.Text(), nullable=True)
    )
    op.add_column(
        "missions",
        sa.Column(
            "execution_readiness",
            sa.String(length=32),
            nullable=False,
            server_default="not_prepared",
        ),
    )
    op.create_foreign_key(
        "fk_missions_approved_by_user_id_users",
        "missions",
        "users",
        ["approved_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_missions_execution_readiness"),
        "missions",
        ["execution_readiness"],
        unique=False,
    )

    # 3. Mission Deliverables
    op.create_table(
        "mission_deliverables",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("mission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("produced_by_agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("deliverable_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("content_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("resource_uri", sa.String(length=500), nullable=True),
        sa.Column(
            "payload_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("sha256_digest", sa.String(length=64), nullable=True),
        sa.Column(
            "validation_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending_validation",
        ),
        sa.Column("validated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["mission_id"], ["missions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["produced_by_agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["validated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_mission_deliverables_organization_id"),
        "mission_deliverables",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mission_deliverables_mission_id"),
        "mission_deliverables",
        ["mission_id"],
        unique=False,
    )
    op.create_index(
        "ix_mission_deliverables_org_mission",
        "mission_deliverables",
        ["organization_id", "mission_id"],
        unique=False,
    )
    op.create_index(
        "ix_mission_deliverables_validation",
        "mission_deliverables",
        ["validation_status"],
        unique=False,
    )

    # 4. Skill Executions Registry
    op.create_table(
        "skill_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("mission_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("skill_slug", sa.String(length=128), nullable=False),
        sa.Column("skill_version", sa.String(length=64), nullable=False, server_default="1.0.0"),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "granted_permissions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="prepared"),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("result_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "executed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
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
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["mission_id"], ["missions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_skill_executions_organization_id"),
        "skill_executions",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_executions_mission_id"),
        "skill_executions",
        ["mission_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_executions_skill_id"),
        "skill_executions",
        ["skill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_executions_agent_id"),
        "skill_executions",
        ["agent_id"],
        unique=False,
    )
    op.create_index(
        "ix_skill_executions_org_mission",
        "skill_executions",
        ["organization_id", "mission_id"],
        unique=False,
    )
    op.create_index(
        "ix_skill_executions_skill_status",
        "skill_executions",
        ["skill_id", "status"],
        unique=False,
    )

    # 5. Resource Locks
    op.create_table(
        "resource_locks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("mission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resource_key", sa.String(length=255), nullable=False),
        sa.Column("holder_agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.ForeignKeyConstraint(["holder_agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["mission_id"], ["missions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "resource_key", name="uq_resource_locks_org_key"),
    )
    op.create_index(
        op.f("ix_resource_locks_organization_id"),
        "resource_locks",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_resource_locks_mission_id"),
        "resource_locks",
        ["mission_id"],
        unique=False,
    )
    op.create_index(
        "ix_resource_locks_mission", "resource_locks", ["mission_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_resource_locks_mission", table_name="resource_locks")
    op.drop_index(op.f("ix_resource_locks_mission_id"), table_name="resource_locks")
    op.drop_index(op.f("ix_resource_locks_organization_id"), table_name="resource_locks")
    op.drop_table("resource_locks")

    op.drop_index("ix_skill_executions_skill_status", table_name="skill_executions")
    op.drop_index("ix_skill_executions_org_mission", table_name="skill_executions")
    op.drop_index(op.f("ix_skill_executions_agent_id"), table_name="skill_executions")
    op.drop_index(op.f("ix_skill_executions_skill_id"), table_name="skill_executions")
    op.drop_index(op.f("ix_skill_executions_mission_id"), table_name="skill_executions")
    op.drop_index(op.f("ix_skill_executions_organization_id"), table_name="skill_executions")
    op.drop_table("skill_executions")

    op.drop_index("ix_mission_deliverables_validation", table_name="mission_deliverables")
    op.drop_index("ix_mission_deliverables_org_mission", table_name="mission_deliverables")
    op.drop_index(op.f("ix_mission_deliverables_mission_id"), table_name="mission_deliverables")
    op.drop_index(
        op.f("ix_mission_deliverables_organization_id"), table_name="mission_deliverables"
    )
    op.drop_table("mission_deliverables")

    op.drop_index(op.f("ix_missions_execution_readiness"), table_name="missions")
    op.drop_constraint("fk_missions_approved_by_user_id_users", "missions", type_="foreignkey")
    op.drop_column("missions", "execution_readiness")
    op.drop_column("missions", "approval_invalidated_reason")
    op.drop_column("missions", "approved_at")
    op.drop_column("missions", "approved_by_user_id")
    op.drop_column("missions", "plan_checksum")
    op.drop_column("missions", "plan_version")

    op.drop_index(op.f("ix_runtime_sessions_lifecycle_state"), table_name="runtime_sessions")
    op.drop_column("runtime_sessions", "termination_reason")
    op.drop_column("runtime_sessions", "restart_count")
    op.drop_column("runtime_sessions", "resource_usage")
    op.drop_column("runtime_sessions", "resource_limits")
    op.drop_column("runtime_sessions", "last_heartbeat_at")
    op.drop_column("runtime_sessions", "process_pid")
    op.drop_column("runtime_sessions", "lifecycle_state")
