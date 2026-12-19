"""Phase 4.4 conversational Awa state & LLM metadata columns.

Revision ID: 20261219_0007
Revises: 20261219_0006
Create Date: 20261219 06:40:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261219_0007"
down_revision: str | None = "20261219_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("analysis_state", sa.String(length=32), nullable=False, server_default="idle"),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "identified_objectives",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "identified_constraints",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "missing_information",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "planning_context",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )

    op.add_column(
        "awa_plan_drafts",
        sa.Column("provider_name", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "awa_plan_drafts",
        sa.Column("model_name", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "awa_plan_drafts",
        sa.Column("turn_type", sa.String(length=32), nullable=False, server_default="new_request"),
    )
    op.add_column(
        "awa_plan_drafts",
        sa.Column(
            "usage_stats",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("awa_plan_drafts", "usage_stats")
    op.drop_column("awa_plan_drafts", "turn_type")
    op.drop_column("awa_plan_drafts", "model_name")
    op.drop_column("awa_plan_drafts", "provider_name")

    op.drop_column("conversations", "planning_context")
    op.drop_column("conversations", "missing_information")
    op.drop_column("conversations", "identified_constraints")
    op.drop_column("conversations", "identified_objectives")
    op.drop_column("conversations", "analysis_state")
