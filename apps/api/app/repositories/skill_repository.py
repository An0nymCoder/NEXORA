from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.skill import (
    MissionSkillSelection,
    Skill,
    SkillImportLog,
    SkillReviewHistory,
)


class SkillRepository:
    """PostgreSQL repository for Skill Manager catalog, logs, reviews, and mission selections."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, skill_id: uuid.UUID) -> Skill | None:
        stmt = select(Skill).where(Skill.id == skill_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_slug(self, organization_id: uuid.UUID, slug: str) -> Skill | None:
        stmt = select(Skill).where(Skill.organization_id == organization_id, Skill.slug == slug)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_skills(
        self,
        *,
        organization_id: uuid.UUID,
        status: str | None = None,
        domain: str | None = None,
        risk_level: str | None = None,
        search: str | None = None,
        limit: int = 200,
    ) -> list[Skill]:
        stmt = select(Skill).where(Skill.organization_id == organization_id)
        if status:
            stmt = stmt.where(Skill.status == status.strip())
        if domain:
            stmt = stmt.where(Skill.domain == domain.strip())
        if risk_level:
            stmt = stmt.where(Skill.risk_level == risk_level.strip())
        if search:
            q = f"%{search.strip()}%"
            stmt = stmt.where(
                Skill.slug.ilike(q)
                | Skill.name.ilike(q)
                | Skill.description.ilike(q)
                | Skill.category.ilike(q)
            )
        stmt = stmt.order_by(Skill.domain.asc(), Skill.slug.asc()).limit(limit)
        return list((await self.session.execute(stmt)).scalars().all())

    async def count_by_field(self, organization_id: uuid.UUID, field_name: str) -> dict[str, int]:
        col = getattr(Skill, field_name)
        stmt = (
            select(col, func.count())
            .where(Skill.organization_id == organization_id)
            .group_by(col)
        )
        rows = (await self.session.execute(stmt)).all()
        return {str(key): int(count) for key, count in rows}

    async def list_import_logs(
        self,
        *,
        organization_id: uuid.UUID,
        skill_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> list[SkillImportLog]:
        stmt = select(SkillImportLog).where(SkillImportLog.organization_id == organization_id)
        if skill_id is not None:
            stmt = stmt.where(SkillImportLog.skill_id == skill_id)
        stmt = stmt.order_by(SkillImportLog.created_at.desc()).limit(limit)
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_review_history(self, skill_id: uuid.UUID) -> list[SkillReviewHistory]:
        stmt = (
            select(SkillReviewHistory)
            .where(SkillReviewHistory.skill_id == skill_id)
            .order_by(SkillReviewHistory.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_mission_selections(
        self, mission_id: uuid.UUID
    ) -> list[tuple[MissionSkillSelection, Skill]]:
        stmt = (
            select(MissionSkillSelection, Skill)
            .join(Skill, Skill.id == MissionSkillSelection.skill_id)
            .where(MissionSkillSelection.mission_id == mission_id)
            .order_by(MissionSkillSelection.created_at.asc())
        )
        return list((await self.session.execute(stmt)).all())
