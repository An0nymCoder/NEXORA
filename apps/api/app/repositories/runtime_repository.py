from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.runtime_session import RuntimeSession


class RuntimeRepository:
    """Repository for PostgreSQL-persisted runtime execution sessions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, record: RuntimeSession) -> RuntimeSession:
        self.session.add(record)
        await self.session.flush()
        await self.session.refresh(record)
        return record

    async def get_by_id(self, session_id: uuid.UUID) -> RuntimeSession | None:
        stmt = select(RuntimeSession).where(RuntimeSession.id == session_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_recent(
        self,
        *,
        organization_id: uuid.UUID,
        mission_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> list[RuntimeSession]:
        stmt = select(RuntimeSession).where(RuntimeSession.organization_id == organization_id)
        if mission_id is not None:
            stmt = stmt.where(RuntimeSession.mission_id == mission_id)
        stmt = stmt.order_by(RuntimeSession.created_at.desc()).limit(limit)
        return list((await self.session.execute(stmt)).scalars().all())
