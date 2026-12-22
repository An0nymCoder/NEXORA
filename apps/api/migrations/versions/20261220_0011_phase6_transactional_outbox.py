"""Add transactional outbox table for reliable event publication.

Revision ID: 20261220_0011
Revises: 20261219_0010
Create Date: 2026-12-20 14:45:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261220_0011"
down_revision: str | None = "20261219_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "event_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence_id", sa.BigInteger(), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("channel", sa.String(length=100), nullable=False, server_default="nexora:events"),
        sa.Column("payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organization.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index(op.f("ix_event_outbox_event_id"), "event_outbox", ["event_id"], unique=True)
    op.create_index(
        op.f("ix_event_outbox_sequence_id"), "event_outbox", ["sequence_id"], unique=False
    )
    op.create_index(
        op.f("ix_event_outbox_organization_id"),
        "event_outbox",
        ["organization_id"],
        unique=False,
    )
    op.create_index(op.f("ix_event_outbox_status"), "event_outbox", ["status"], unique=False)
    op.create_index(
        op.f("ix_event_outbox_next_attempt_at"),
        "event_outbox",
        ["next_attempt_at"],
        unique=False,
    )
    op.create_index(
        "ix_event_outbox_status_next_attempt",
        "event_outbox",
        ["status", "next_attempt_at", "sequence_id"],
        unique=False,
    )
    op.create_index(
        "ix_event_outbox_org_status",
        "event_outbox",
        ["organization_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_event_outbox_org_status", table_name="event_outbox")
    op.drop_index("ix_event_outbox_status_next_attempt", table_name="event_outbox")
    op.drop_index(op.f("ix_event_outbox_next_attempt_at"), table_name="event_outbox")
    op.drop_index(op.f("ix_event_outbox_status"), table_name="event_outbox")
    op.drop_index(op.f("ix_event_outbox_organization_id"), table_name="event_outbox")
    op.drop_index(op.f("ix_event_outbox_sequence_id"), table_name="event_outbox")
    op.drop_index(op.f("ix_event_outbox_event_id"), table_name="event_outbox")
    op.drop_table("event_outbox")
