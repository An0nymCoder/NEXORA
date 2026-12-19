from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.plan_draft import AwaPlanDraft


class PlanDraftRepository:
    """PostgreSQL repository for Awa structured mission plan drafts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, draft_id: uuid.UUID) -> AwaPlanDraft | None:
        stmt = select(AwaPlanDraft).where(AwaPlanDraft.id == draft_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_drafts(
        self,
        *,
        organization_id: uuid.UUID,
        status: str | None = None,
        conversation_id: uuid.UUID | None = None,
        limit: int = 100,
    ) -> list[AwaPlanDraft]:
        stmt = select(AwaPlanDraft).where(AwaPlanDraft.organization_id == organization_id)
        if status:
            stmt = stmt.where(AwaPlanDraft.status == status.strip())
        if conversation_id is not None:
            stmt = stmt.where(AwaPlanDraft.conversation_id == conversation_id)
        stmt = stmt.order_by(AwaPlanDraft.created_at.desc()).limit(limit)
        return list((await self.session.execute(stmt)).scalars().all())

    async def count_by_status(self, organization_id: uuid.UUID) -> dict[str, int]:
        stmt = (
            select(AwaPlanDraft.status, func.count())
            .where(AwaPlanDraft.organization_id == organization_id)
            .group_by(AwaPlanDraft.status)
        )
        rows = (await self.session.execute(stmt)).all()
        return {str(status_val): int(count_val) for status_val, count_val in rows}
