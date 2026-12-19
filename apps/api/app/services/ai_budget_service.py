from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.ai_budget import AiBudgetAccount, AiBudgetReservation
from app.database.models.plan_draft import AwaPlanDraft
from app.modules.ai_gateway.port import GatewayUsage
from app.modules.ai_gateway.pricing import estimate_reservation_envelope, resolve_usage_cost
from app.repositories.audit_repository import AuditRepository


def current_utc_month(now: datetime | None = None) -> str:
    ts = now or datetime.now(UTC)
    return ts.astimezone(UTC).strftime("%Y-%m")


class AiBudgetService:
    """PostgreSQL-authoritative atomic monthly USD & token budget reservation ledger."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditRepository(session)

    async def _lock_account(self, organization_id: uuid.UUID, period_month: str) -> AiBudgetAccount:
        stmt = (
            pg_insert(AiBudgetAccount)
            .values(
                id=uuid.uuid4(),
                organization_id=organization_id,
                period_month=period_month,
                spent_usd=0.0,
                reserved_usd=0.0,
                spent_tokens=0,
                reserved_tokens=0,
                calls_count=0,
                unknown_cost_calls=0,
            )
            .on_conflict_do_nothing(index_elements=["organization_id", "period_month"])
        )
        await self.session.execute(stmt)
        row = (
            await self.session.execute(
                select(AiBudgetAccount)
                .where(
                    AiBudgetAccount.organization_id == organization_id,
                    AiBudgetAccount.period_month == period_month,
                )
                .with_for_update()
            )
        ).scalar_one()
        return row

    async def _expire_stale_reservations(
        self,
        *,
        acct: AiBudgetAccount,
        now_utc: datetime,
    ) -> int:
        stale_rows = list(
            (
                await self.session.execute(
                    select(AiBudgetReservation)
                    .where(
                        AiBudgetReservation.organization_id == acct.organization_id,
                        AiBudgetReservation.period_month == acct.period_month,
                        AiBudgetReservation.status == "RESERVED",
                        AiBudgetReservation.expires_at <= now_utc,
                    )
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        expired_count = 0
        for res in stale_rows:
            acct.reserved_usd = max(0.0, round(acct.reserved_usd - float(res.reserved_usd), 6))
            acct.reserved_tokens = max(0, int(acct.reserved_tokens) - int(res.reserved_tokens))
            res.status = "EXPIRED"
            res.settled_at = now_utc
            res.failure_reason = "Reservation TTL expired before settlement."
            expired_count += 1
        return expired_count

    async def reserve(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        conversation_id: uuid.UUID | None,
        provider: str,
        model: str,
        ip_address: str | None = None,
        now_utc: datetime | None = None,
    ) -> AiBudgetReservation:
        """Atomically verify & lock budget/token envelope before calling an AI provider."""
        now = now_utc or datetime.now(UTC)
        period = current_utc_month(now)
        corr_id = correlation_id_ctx.get()

        req_usd, envelope_cost_status, req_tokens = estimate_reservation_envelope(
            settings=self.settings,
            provider=provider,
            model=model,
        )

        # Positive USD budget requires known/configured valuation (or local_free Ollama).
        if self.settings.AI_MONTHLY_BUDGET_USD > 0 and req_usd is None:
            await self.audit.record(
                actor_user_id=user_id,
                actor_type="user" if user_id else "system",
                action="awa.llm.budget_pricing_unavailable",
                target_type="organization",
                target_id=str(organization_id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={
                    "provider": provider,
                    "model": model,
                    "monthly_budget_usd": self.settings.AI_MONTHLY_BUDGET_USD,
                    "cost_status": envelope_cost_status,
                },
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Budget mensuel USD actif ({self.settings.AI_MONTHLY_BUDGET_USD:.2f} USD), "
                    f"mais aucune tarification fiable n'est configurée pour '{provider}:{model}'. "
                    "Configurez AI_MODEL_PRICING_JSON ou utilisez AI_MONTHLY_TOKEN_LIMIT."
                ),
            )

        effective_req_usd = float(req_usd or 0.0)
        acct = await self._lock_account(organization_id, period)
        await self._expire_stale_reservations(acct=acct, now_utc=now)

        if self.settings.AI_MONTHLY_BUDGET_USD > 0:
            projected_usd = float(acct.spent_usd) + float(acct.reserved_usd) + effective_req_usd
            if projected_usd > float(self.settings.AI_MONTHLY_BUDGET_USD) + 1e-9:
                await self.audit.record(
                    actor_user_id=user_id,
                    actor_type="user" if user_id else "system",
                    action="awa.llm.budget_exceeded",
                    target_type="organization",
                    target_id=str(organization_id),
                    status="denied",
                    correlation_id=corr_id,
                    ip_address=ip_address,
                    details={
                        "period_month": period,
                        "spent_usd": round(float(acct.spent_usd), 6),
                        "reserved_usd": round(float(acct.reserved_usd), 6),
                        "requested_envelope_usd": effective_req_usd,
                        "monthly_budget_usd": self.settings.AI_MONTHLY_BUDGET_USD,
                    },
                )
                await self.session.commit()
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Budget mensuel AI Gateway insuffisant ({acct.spent_usd:.4f} dépensé + "
                        f"{acct.reserved_usd:.4f} réservé / "
                        f"{self.settings.AI_MONTHLY_BUDGET_USD:.2f} USD)."
                    ),
                )

        if self.settings.AI_MONTHLY_TOKEN_LIMIT > 0:
            projected_tokens = int(acct.spent_tokens) + int(acct.reserved_tokens) + req_tokens
            if projected_tokens > int(self.settings.AI_MONTHLY_TOKEN_LIMIT):
                await self.audit.record(
                    actor_user_id=user_id,
                    actor_type="user" if user_id else "system",
                    action="awa.llm.token_limit_exceeded",
                    target_type="organization",
                    target_id=str(organization_id),
                    status="denied",
                    correlation_id=corr_id,
                    ip_address=ip_address,
                    details={
                        "period_month": period,
                        "spent_tokens": int(acct.spent_tokens),
                        "reserved_tokens": int(acct.reserved_tokens),
                        "requested_envelope_tokens": req_tokens,
                        "monthly_token_limit": self.settings.AI_MONTHLY_TOKEN_LIMIT,
                    },
                )
                await self.session.commit()
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Plafond mensuel de tokens AI Gateway atteint ({acct.spent_tokens} "
                        f"utilisés + {acct.reserved_tokens} réservés / "
                        f"{self.settings.AI_MONTHLY_TOKEN_LIMIT} max)."
                    ),
                )

        acct.reserved_usd = round(float(acct.reserved_usd) + effective_req_usd, 6)
        acct.reserved_tokens = int(acct.reserved_tokens) + req_tokens

        reservation = AiBudgetReservation(
            organization_id=organization_id,
            period_month=period,
            user_id=user_id,
            conversation_id=conversation_id,
            provider_name=provider,
            model_name=model,
            status="RESERVED",
            reserved_usd=effective_req_usd,
            actual_usd=None,
            reserved_tokens=req_tokens,
            actual_tokens=0,
            cost_status=envelope_cost_status,
            expires_at=now + timedelta(seconds=self.settings.AI_RESERVATION_TTL_SECONDS),
        )
        self.session.add(reservation)
        await self.session.flush()
        await self.audit.record(
            actor_user_id=user_id,
            actor_type="user" if user_id else "system",
            action="awa.llm.budget_reserved",
            target_type="ai_budget_reservation",
            target_id=str(reservation.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "period_month": period,
                "provider": provider,
                "model": model,
                "reserved_usd": effective_req_usd,
                "reserved_tokens": req_tokens,
                "cost_status": envelope_cost_status,
            },
        )
        await self.session.commit()
        await self.session.refresh(reservation)
        return reservation

    async def commit_reservation(
        self,
        *,
        reservation_id: uuid.UUID,
        raw_usage: dict[str, Any] | GatewayUsage,
        provider: str,
        model: str,
        draft_id: uuid.UUID | None = None,
    ) -> GatewayUsage:
        """Reconcile a reservation with actual tokens and known/estimated/unavailable cost."""
        parsed = (
            raw_usage
            if isinstance(raw_usage, GatewayUsage)
            else GatewayUsage.model_validate(raw_usage or {})
        )
        resolved = resolve_usage_cost(
            settings=self.settings,
            provider=provider,
            model=model,
            usage=parsed,
        )

        res = (
            await self.session.execute(
                select(AiBudgetReservation)
                .where(AiBudgetReservation.id == reservation_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if res is None:
            return resolved

        acct = await self._lock_account(res.organization_id, res.period_month)
        now = datetime.now(UTC)

        if res.status == "RESERVED":
            acct.reserved_usd = max(
                0.0, round(float(acct.reserved_usd) - float(res.reserved_usd), 6)
            )
            acct.reserved_tokens = max(0, int(acct.reserved_tokens) - int(res.reserved_tokens))

        if res.status in {"RESERVED", "EXPIRED"}:
            acct.spent_tokens = int(acct.spent_tokens) + int(resolved.total_tokens)
            acct.calls_count = int(acct.calls_count) + 1
            if resolved.estimated_cost_usd is not None:
                acct.spent_usd = round(
                    float(acct.spent_usd) + float(resolved.estimated_cost_usd), 6
                )
            if resolved.cost_status == "unavailable":
                acct.unknown_cost_calls = int(acct.unknown_cost_calls) + 1

            res.status = "COMMITTED"
            res.draft_id = draft_id
            res.actual_tokens = int(resolved.total_tokens)
            res.actual_usd = resolved.estimated_cost_usd
            res.cost_status = resolved.cost_status
            res.settled_at = now
            await self.audit.record(
                actor_user_id=res.user_id,
                actor_type="user" if res.user_id else "system",
                action="awa.llm.budget_committed",
                target_type="ai_budget_reservation",
                target_id=str(res.id),
                status="success",
                correlation_id=correlation_id_ctx.get(),
                details={
                    "period_month": res.period_month,
                    "actual_tokens": resolved.total_tokens,
                    "actual_usd": resolved.estimated_cost_usd,
                    "cost_status": resolved.cost_status,
                },
            )
            await self.session.flush()
        return resolved

    async def release_reservation(
        self,
        *,
        reservation_id: uuid.UUID,
        reason: str,
    ) -> None:
        """Release a reserved envelope back to the organization monthly account on error/timeout."""
        res = (
            await self.session.execute(
                select(AiBudgetReservation)
                .where(AiBudgetReservation.id == reservation_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if res is None or res.status != "RESERVED":
            return

        acct = await self._lock_account(res.organization_id, res.period_month)
        acct.reserved_usd = max(0.0, round(float(acct.reserved_usd) - float(res.reserved_usd), 6))
        acct.reserved_tokens = max(0, int(acct.reserved_tokens) - int(res.reserved_tokens))
        res.status = "RELEASED"
        res.settled_at = datetime.now(UTC)
        res.failure_reason = reason[:500]
        await self.audit.record(
            actor_user_id=res.user_id,
            actor_type="user" if res.user_id else "system",
            action="awa.llm.budget_released",
            target_type="ai_budget_reservation",
            target_id=str(res.id),
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={
                "period_month": res.period_month,
                "released_usd": res.reserved_usd,
                "released_tokens": res.reserved_tokens,
                "reason": res.failure_reason,
            },
        )
        await self.session.commit()

    async def get_monthly_status(
        self,
        *,
        organization_id: uuid.UUID,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Read-only summary of monthly usage, active reservations, and cost availability."""
        now = now_utc or datetime.now(UTC)
        period = current_utc_month(now)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        acct = (
            await self.session.execute(
                select(AiBudgetAccount).where(
                    AiBudgetAccount.organization_id == organization_id,
                    AiBudgetAccount.period_month == period,
                )
            )
        ).scalar_one_or_none()

        active_res_rows = (
            await self.session.execute(
                select(
                    func.coalesce(func.sum(AiBudgetReservation.reserved_usd), 0.0),
                    func.coalesce(func.sum(AiBudgetReservation.reserved_tokens), 0),
                ).where(
                    AiBudgetReservation.organization_id == organization_id,
                    AiBudgetReservation.period_month == period,
                    AiBudgetReservation.status == "RESERVED",
                    AiBudgetReservation.expires_at > now,
                )
            )
        ).one()
        active_reserved_usd = round(float(active_res_rows[0] or 0.0), 6)
        active_reserved_tokens = int(active_res_rows[1] or 0)

        status_counts = dict(
            (
                await self.session.execute(
                    select(AiBudgetReservation.cost_status, func.count())
                    .where(
                        AiBudgetReservation.organization_id == organization_id,
                        AiBudgetReservation.period_month == period,
                        AiBudgetReservation.status == "COMMITTED",
                    )
                    .group_by(AiBudgetReservation.cost_status)
                )
            ).all()
        )

        drafts_rows = (
            await self.session.execute(
                select(AwaPlanDraft.usage_stats).where(
                    AwaPlanDraft.organization_id == organization_id,
                    AwaPlanDraft.created_at >= month_start,
                    AwaPlanDraft.ai_gateway_connected.is_(True),
                )
            )
        ).scalars().all()
        in_tokens = 0
        out_tokens = 0
        for u in drafts_rows:
            if isinstance(u, dict):
                in_tokens += int(u.get("input_tokens") or 0)
                out_tokens += int(u.get("output_tokens") or 0)

        calls_count = int(acct.calls_count) if acct else 0
        total_tokens = int(acct.spent_tokens) if acct else 0
        unknown_cost_calls = int(acct.unknown_cost_calls) if acct else 0
        known_usd = round(float(acct.spent_usd), 6) if acct else 0.0

        priced_calls = int(status_counts.get("known", 0)) + int(status_counts.get("estimated", 0))
        local_calls = int(status_counts.get("local_free", 0))
        cost_usd: float | None
        if calls_count == 0:
            overall, cost_usd = "no_usage", 0.0
        elif unknown_cost_calls > 0 and priced_calls == 0 and local_calls == 0:
            overall, cost_usd = "unavailable", None
        elif unknown_cost_calls > 0:
            overall, cost_usd = "partial", known_usd
        elif priced_calls == 0:
            overall, cost_usd = "local_free", 0.0
        elif int(status_counts.get("estimated", 0)) > 0:
            overall, cost_usd = "estimated", known_usd
        else:
            overall, cost_usd = "known", known_usd

        return {
            "period_month": period,
            "calls_count": calls_count,
            "input_tokens": in_tokens,
            "output_tokens": out_tokens,
            "total_tokens": total_tokens,
            "reserved_tokens": active_reserved_tokens,
            "reserved_usd": active_reserved_usd,
            "estimated_cost_usd": cost_usd,
            "cost_status": overall,
            "unknown_cost_calls": unknown_cost_calls,
        }
