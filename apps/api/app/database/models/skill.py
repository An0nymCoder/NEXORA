from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Skill(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted NEXORA Skill Manager catalog item with quarantine, analysis, and review state."""

    __tablename__ = "skills"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_skills_org_slug"),
        Index("ix_skills_status_risk", "status", "risk_level"),
        Index("ix_skills_domain_status", "domain", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organization.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(140), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    domain: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    tags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    source_group: Mapped[str] = mapped_column(String(120), nullable=False)
    source_relative_path: Mapped[str] = mapped_column(String(500), nullable=False)
    canonical_source_path: Mapped[str] = mapped_column(String(600), nullable=False)
    quarantine_path: Mapped[str | None] = mapped_column(String(600), nullable=True)

    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="DISCOVERED", index=True
    )
    risk_level: Mapped[str] = mapped_column(
        String(24), nullable=False, default="medium", index=True
    )
    sha256_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    source_modified_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    file_inventory: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    has_scripts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    script_files: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    declared_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    unknown_metadata_fields: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    static_analysis: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    score_total: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    compatible_departments: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    instructions_markdown: Mapped[str] = mapped_column(Text, nullable=False, default="")

    review_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_analyzed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    review_history: Mapped[list[SkillReviewHistory]] = relationship(
        back_populates="skill",
        cascade="all, delete-orphan",
        order_by="SkillReviewHistory.created_at.desc()",
    )


class SkillImportLog(UUIDPrimaryKeyMixin, Base):
    """Append-only log of skill discovery, quarantine import, tamper detection, and rejections."""

    __tablename__ = "skill_import_logs"
    __table_args__ = (
        Index("ix_skill_import_logs_slug_created", "skill_slug", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organization.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    skill_slug: Mapped[str] = mapped_column(String(140), nullable=False)
    action: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    status_after: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sha256_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_path: Mapped[str] = mapped_column(String(600), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )


class SkillReviewHistory(UUIDPrimaryKeyMixin, Base):
    """Immutable history of every validation status transition for a skill."""

    __tablename__ = "skill_review_history"
    __table_args__ = (
        Index("ix_skill_review_history_skill_created", "skill_id", "created_at"),
    )

    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[str] = mapped_column(String(32), nullable=False)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    sha256_at_review: Mapped[str | None] = mapped_column(String(64), nullable=True)
    risk_level_at_review: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    skill: Mapped[Skill] = relationship(back_populates="review_history")


class MissionSkillSelection(UUIDPrimaryKeyMixin, Base):
    """Persisted record of an approved skill projected into an isolated mission workspace."""

    __tablename__ = "mission_skill_selections"
    __table_args__ = (
        UniqueConstraint("mission_id", "skill_id", name="uq_mission_skill_selection"),
    )

    mission_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("missions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    selected_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    sha256_verified: Mapped[str] = mapped_column(String(64), nullable=False)
    workspace_projection_path: Mapped[str] = mapped_column(String(600), nullable=False)
    selection_rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    score_snapshot: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class SkillExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Audit and traceability record for every prepared or simulated skill execution."""

    __tablename__ = "skill_executions"
    __table_args__ = (
        Index("ix_skill_executions_org_mission", "organization_id", "mission_id"),
        Index("ix_skill_executions_skill_status", "skill_id", "status"),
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
        index=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    skill_slug: Mapped[str] = mapped_column(String(140), nullable=False)
    skill_version: Mapped[str] = mapped_column(String(64), nullable=False, default="1.0.0")
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    granted_permissions: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="prepared")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    result_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class AgentSkill(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized binding between an agent and a catalog skill within an organization."""

    __tablename__ = "agent_skills"
    __table_args__ = (
        UniqueConstraint("agent_id", "skill_id", name="uq_agent_skills_agent_skill"),
        Index("ix_agent_skills_org_agent", "organization_id", "agent_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organization.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
