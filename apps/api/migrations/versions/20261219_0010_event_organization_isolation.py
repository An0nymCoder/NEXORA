"""Store organization scope on persisted events for SSE/org isolation.

Revision ID: 20261219_0010
Revises: 20261219_0009
Create Date: 2026-12-19 17:30:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0010"
down_revision: str | None = "20261219_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("events", sa.Column("organization_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_events_organization_id_organization",
        "events",
        "organization",
        ["organization_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_events_organization_id"), "events", ["organization_id"], unique=False)
    op.create_index(
        "ix_events_org_sequence", "events", ["organization_id", "sequence_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_events_org_sequence", table_name="events")
    op.drop_index(op.f("ix_events_organization_id"), table_name="events")
    op.drop_constraint("fk_events_organization_id_organization", "events", type_="foreignkey")
    op.drop_column("events", "organization_id")
