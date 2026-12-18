from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.database.models.agent import Agent
    from app.database.models.organization import Organization


class Department(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Company department (management + 4 operational departments)."""

    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("organization_id", "slug", name="uq_departments_org_slug"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("organization.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    mission: Mapped[str] = mapped_column(Text, nullable=False, default="")
    color_hex: Mapped[str] = mapped_column(String(16), nullable=False, default="#4fd1ff")
    is_operational: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    organization: Mapped[Organization] = relationship(back_populates="departments")
    agents: Mapped[list[Agent]] = relationship(
        back_populates="department",
        cascade="all, delete-orphan",
    )
