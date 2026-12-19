"""Phase 4.2 Skill Manager tables (skills, import logs, review history, mission selections).

Revision ID: 20261218_0005
Revises: 20261218_0004
Create Date: 20261219 06:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261218_0005"
down_revision: str | None = "20261218_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "skills",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("domain", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=120), nullable=False),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("source_group", sa.String(length=120), nullable=False),
        sa.Column("source_relative_path", sa.String(length=500), nullable=False),
        sa.Column("canonical_source_path", sa.String(length=600), nullable=False),
        sa.Column("quarantine_path", sa.String(length=600), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="DISCOVERED"),
        sa.Column("risk_level", sa.String(length=24), nullable=False, server_default="medium"),
        sa.Column("sha256_digest", sa.String(length=64), nullable=False),
        sa.Column(
            "source_modified_detected",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "file_inventory",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "has_scripts", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "script_files",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "declared_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "unknown_metadata_fields",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "static_analysis",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("score_total", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "score_breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "compatible_departments",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("instructions_markdown", sa.Text(), nullable=False, server_default=""),
        sa.Column("review_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_analyzed_at", sa.DateTime(timezone=True), nullable=True),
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
            name=op.f("fk_skills_organization_id_organization"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by_user_id"],
            ["users.id"],
            name=op.f("fk_skills_reviewed_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skills")),
        sa.UniqueConstraint("organization_id", "slug", name="uq_skills_org_slug"),
    )
    op.create_index(op.f("ix_skills_category"), "skills", ["category"], unique=False)
    op.create_index(op.f("ix_skills_domain"), "skills", ["domain"], unique=False)
    op.create_index("ix_skills_domain_status", "skills", ["domain", "status"], unique=False)
    op.create_index(
        op.f("ix_skills_organization_id"), "skills", ["organization_id"], unique=False
    )
    op.create_index(op.f("ix_skills_risk_level"), "skills", ["risk_level"], unique=False)
    op.create_index(op.f("ix_skills_slug"), "skills", ["slug"], unique=False)
    op.create_index(op.f("ix_skills_status"), "skills", ["status"], unique=False)
    op.create_index("ix_skills_status_risk", "skills", ["status", "risk_level"], unique=False)

    op.create_table(
        "skill_import_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("skill_slug", sa.String(length=140), nullable=False),
        sa.Column("action", sa.String(length=48), nullable=False),
        sa.Column("status_after", sa.String(length=32), nullable=True),
        sa.Column("sha256_digest", sa.String(length=64), nullable=True),
        sa.Column("source_path", sa.String(length=600), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_skill_import_logs_actor_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organization.id"],
            name=op.f("fk_skill_import_logs_organization_id_organization"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_skill_import_logs_skill_id_skills"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skill_import_logs")),
    )
    op.create_index(
        op.f("ix_skill_import_logs_action"), "skill_import_logs", ["action"], unique=False
    )
    op.create_index(
        op.f("ix_skill_import_logs_created_at"),
        "skill_import_logs",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_import_logs_organization_id"),
        "skill_import_logs",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_import_logs_skill_id"),
        "skill_import_logs",
        ["skill_id"],
        unique=False,
    )
    op.create_index(
        "ix_skill_import_logs_slug_created",
        "skill_import_logs",
        ["skill_slug", "created_at"],
        unique=False,
    )

    op.create_table(
        "skill_review_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=False),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("sha256_at_review", sa.String(length=64), nullable=True),
        sa.Column("risk_level_at_review", sa.String(length=24), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_skill_review_history_actor_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_skill_review_history_skill_id_skills"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skill_review_history")),
    )
    op.create_index(
        op.f("ix_skill_review_history_created_at"),
        "skill_review_history",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_skill_review_history_skill_id"),
        "skill_review_history",
        ["skill_id"],
        unique=False,
    )
    op.create_index(
        "ix_skill_review_history_skill_created",
        "skill_review_history",
        ["skill_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "mission_skill_selections",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("mission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("selected_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("sha256_verified", sa.String(length=64), nullable=False),
        sa.Column("workspace_projection_path", sa.String(length=600), nullable=False),
        sa.Column("selection_rationale", sa.Text(), nullable=False, server_default=""),
        sa.Column("score_snapshot", sa.Float(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["mission_id"],
            ["missions.id"],
            name=op.f("fk_mission_skill_selections_mission_id_missions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["selected_by_user_id"],
            ["users.id"],
            name=op.f("fk_mission_skill_selections_selected_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.id"],
            name=op.f("fk_mission_skill_selections_skill_id_skills"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mission_skill_selections")),
        sa.UniqueConstraint("mission_id", "skill_id", name="uq_mission_skill_selection"),
    )
    op.create_index(
        op.f("ix_mission_skill_selections_mission_id"),
        "mission_skill_selections",
        ["mission_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mission_skill_selections_skill_id"),
        "mission_skill_selections",
        ["skill_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_mission_skill_selections_skill_id"), table_name="mission_skill_selections"
    )
    op.drop_index(
        op.f("ix_mission_skill_selections_mission_id"), table_name="mission_skill_selections"
    )
    op.drop_table("mission_skill_selections")
    op.drop_index("ix_skill_review_history_skill_created", table_name="skill_review_history")
    op.drop_index(op.f("ix_skill_review_history_skill_id"), table_name="skill_review_history")
    op.drop_index(
        op.f("ix_skill_review_history_created_at"), table_name="skill_review_history"
    )
    op.drop_table("skill_review_history")
    op.drop_index("ix_skill_import_logs_slug_created", table_name="skill_import_logs")
    op.drop_index(op.f("ix_skill_import_logs_skill_id"), table_name="skill_import_logs")
    op.drop_index(op.f("ix_skill_import_logs_organization_id"), table_name="skill_import_logs")
    op.drop_index(op.f("ix_skill_import_logs_created_at"), table_name="skill_import_logs")
    op.drop_index(op.f("ix_skill_import_logs_action"), table_name="skill_import_logs")
    op.drop_table("skill_import_logs")
    op.drop_index("ix_skills_status_risk", table_name="skills")
    op.drop_index(op.f("ix_skills_status"), table_name="skills")
    op.drop_index(op.f("ix_skills_slug"), table_name="skills")
    op.drop_index(op.f("ix_skills_risk_level"), table_name="skills")
    op.drop_index(op.f("ix_skills_organization_id"), table_name="skills")
    op.drop_index("ix_skills_domain_status", table_name="skills")
    op.drop_index(op.f("ix_skills_domain"), table_name="skills")
    op.drop_index(op.f("ix_skills_category"), table_name="skills")
    op.drop_table("skills")
