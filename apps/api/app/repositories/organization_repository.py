from __future__ import annotations

from sqlalchemy import select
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

    async def list_departments(self, organization_id) -> list[Department]:
        result = await self.session.execute(
            select(Department)
            .where(Department.organization_id == organization_id)
            .order_by(Department.is_operational.asc(), Department.name.asc())
        )
        return list(result.scalars().all())

    async def list_agents(self, organization_id) -> list[Agent]:
        result = await self.session.execute(
            select(Agent)
            .where(Agent.organization_id == organization_id)
            .order_by(Agent.phase.asc(), Agent.is_lead.desc(), Agent.display_name.asc())
        )
        return list(result.scalars().all())
