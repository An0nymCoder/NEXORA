from __future__ import annotations

import uuid
from datetime import UTC, datetime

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

    async def get_monthly_usage_summary(self, organization_id: uuid.UUID) -> dict[str, int | float]:
        """Aggregate real monthly Awa LLM usage statistics persisted in PostgreSQL."""
        now = datetime.now(UTC)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        stmt = select(AwaPlanDraft.usage_stats).where(
            AwaPlanDraft.organization_id == organization_id,
            AwaPlanDraft.created_at >= month_start,
            AwaPlanDraft.ai_gateway_connected.is_(True),
        )
        rows = (await self.session.execute(stmt)).scalars().all()
        calls = 0
        input_tokens = 0
        output_tokens = 0
        total_tokens = 0
        estimated_cost_usd = 0.0
        for usage in rows:
            if not isinstance(usage, dict) or not usage:
                continue
            calls += 1
            in_t = int(usage.get("input_tokens") or 0)
            out_t = int(usage.get("output_tokens") or 0)
            tot_t = int(usage.get("total_tokens") or (in_t + out_t))
            cost = float(usage.get("estimated_cost_usd") or 0.0)
            input_tokens += in_t
            output_tokens += out_t
            total_tokens += tot_t
            estimated_cost_usd += cost
        return {
            "calls_count": calls,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "estimated_cost_usd": round(estimated_cost_usd, 6),
        }
