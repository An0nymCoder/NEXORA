from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.department import Department
from app.database.models.mission import Mission, MissionDependency, MissionLog


class MissionRepository:
    """Repository for missions, subtasks, DAG dependencies, and execution logs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, mission_id: uuid.UUID) -> Mission | None:
        stmt = select(Mission).where(Mission.id == mission_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_missions(
        self,
        organization_id: uuid.UUID,
        *,
        status: str | None = None,
        department_slug: str | None = None,
        assigned_agent_slug: str | None = None,
        priority: str | None = None,
        conversation_id: uuid.UUID | None = None,
        parent_mission_id: uuid.UUID | None = None,
        top_level_only: bool = False,
    ) -> list[Mission]:
        stmt = select(Mission).where(Mission.organization_id == organization_id)

        if status:
            stmt = stmt.where(Mission.status == status.strip())
        if department_slug:
            stmt = stmt.join(Department, Department.id == Mission.department_id).where(
                Department.slug == department_slug.strip()
            )
        if assigned_agent_slug:
            stmt = stmt.join(Agent, Agent.id == Mission.assigned_agent_id).where(
                Agent.slug == assigned_agent_slug.strip()
            )
        if priority:
            stmt = stmt.where(Mission.priority == priority.strip())
        if conversation_id:
            stmt = stmt.where(Mission.conversation_id == conversation_id)
        if parent_mission_id:
            stmt = stmt.where(Mission.parent_mission_id == parent_mission_id)
        elif top_level_only:
            stmt = stmt.where(Mission.parent_mission_id.is_(None))

        stmt = stmt.order_by(Mission.created_at.desc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def count_by_status(self, organization_id: uuid.UUID) -> dict[str, int]:
        stmt = (
            select(Mission.status, func.count())
            .where(Mission.organization_id == organization_id)
            .group_by(Mission.status)
        )
        rows = (await self.session.execute(stmt)).fetchall()
        return {str(status_val): int(cnt) for status_val, cnt in rows}

    async def list_subtasks(self, parent_mission_id: uuid.UUID) -> list[Mission]:
        stmt = (
            select(Mission)
            .where(Mission.parent_mission_id == parent_mission_id)
            .order_by(Mission.created_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_dependencies(self, mission_id: uuid.UUID) -> list[Mission]:
        stmt = (
            select(Mission)
            .join(MissionDependency, MissionDependency.depends_on_mission_id == Mission.id)
            .where(MissionDependency.mission_id == mission_id)
            .order_by(Mission.created_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_blocking_dependents(self, mission_id: uuid.UUID) -> list[Mission]:
        stmt = (
            select(Mission)
            .join(MissionDependency, MissionDependency.mission_id == Mission.id)
            .where(MissionDependency.depends_on_mission_id == mission_id)
            .order_by(Mission.created_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_logs(self, mission_id: uuid.UUID) -> list[MissionLog]:
        stmt = (
            select(MissionLog)
            .where(MissionLog.mission_id == mission_id)
            .order_by(MissionLog.created_at.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_dependency_ids_map(
        self, mission_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[uuid.UUID]]:
        if not mission_ids:
            return {}
        stmt = select(MissionDependency).where(MissionDependency.mission_id.in_(mission_ids))
        rows = (await self.session.execute(stmt)).scalars().all()
        mapping: dict[uuid.UUID, list[uuid.UUID]] = {mid: [] for mid in mission_ids}
        for edge in rows:
            mapping.setdefault(edge.mission_id, []).append(edge.depends_on_mission_id)
        return mapping

    async def get_subtask_counts_map(
        self, mission_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, int]:
        if not mission_ids:
            return {}
        stmt = (
            select(Mission.parent_mission_id, func.count())
            .where(Mission.parent_mission_id.in_(mission_ids))
            .group_by(Mission.parent_mission_id)
        )
        rows = (await self.session.execute(stmt)).fetchall()
        return {parent_id: int(cnt) for parent_id, cnt in rows if parent_id is not None}
