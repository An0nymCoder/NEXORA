from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.department import Department
from app.database.models.organization import Organization


class OrganizationRepository:
    """Repository for organization, departments, and agents."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_organization_by_slug(self, slug: str) -> Organization | None:
        result = await self.session.execute(select(Organization).where(Organization.slug == slug))
        return result.scalar_one_or_none()

    async def get_organization_by_id(self, organization_id: uuid.UUID) -> Organization | None:
        result = await self.session.execute(
            select(Organization).where(Organization.id == organization_id)
        )
        return result.scalar_one_or_none()

    async def list_departments(self, organization_id: uuid.UUID) -> list[Department]:
        result = await self.session.execute(
            select(Department)
            .where(Department.organization_id == organization_id)
            .order_by(Department.is_operational.asc(), Department.name.asc())
        )
        return list(result.scalars().all())

    async def get_department_by_id(
        self,
        department_id: uuid.UUID,
        *,
        organization_id: uuid.UUID | None = None,
    ) -> Department | None:
        stmt = select(Department).where(Department.id == department_id)
        if organization_id is not None:
            stmt = stmt.where(Department.organization_id == organization_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def count_agents_in_department(self, department_id: uuid.UUID) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(Agent).where(Agent.department_id == department_id)
        )
        return int(result.scalar_one())

    async def list_agents(
        self,
        organization_id: uuid.UUID,
        *,
        department_slug: str | None = None,
        phase: int | None = None,
        is_enabled: bool | None = None,
    ) -> list[Agent]:
        stmt = select(Agent).where(Agent.organization_id == organization_id)
        if department_slug:
            stmt = stmt.join(Department, Department.id == Agent.department_id).where(
                Department.slug == department_slug,
                Department.organization_id == organization_id,
            )
        if phase is not None:
            stmt = stmt.where(Agent.phase == phase)
        if is_enabled is not None:
            stmt = stmt.where(Agent.is_enabled == is_enabled)

        stmt = stmt.order_by(Agent.phase.asc(), Agent.is_lead.desc(), Agent.display_name.asc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_agent_by_id(
        self,
        agent_id: uuid.UUID,
        *,
        organization_id: uuid.UUID | None = None,
    ) -> Agent | None:
        stmt = select(Agent).where(Agent.id == agent_id)
        if organization_id is not None:
            stmt = stmt.where(Agent.organization_id == organization_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
