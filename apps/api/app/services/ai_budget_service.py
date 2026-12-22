from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.ai_budget import AiBudgetAccount, AiBudgetReservation
from app.modules.ai_gateway.port import GatewayUsage
from app.modules.ai_gateway.pricing import (
    estimate_reservation_envelope_decimal,
    resolve_usage_cost,
)
from app.repositories.audit_repository import AuditRepository

logger = logging.getLogger(__name__)

_USD_QUANT = Decimal("0.000001")
_ZERO_USD = Decimal("0.000000")


def _to_dec(value: Any) -> Decimal:
    if value is None:
        return _ZERO_USD
    if isinstance(value, Decimal):
        return value.quantize(_USD_QUANT, rounding=ROUND_HALF_UP)
    try:
        return Decimal(str(value)).quantize(_USD_QUANT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return _ZERO_USD


def _has_reported_usage(usage: GatewayUsage) -> bool:
    return (
        usage.total_tokens > 0
        or usage.input_tokens > 0
        or usage.output_tokens > 0
        or usage.thinking_tokens > 0
        or usage.cache_read_tokens > 0
        or (usage.estimated_cost_usd is not None and usage.estimated_cost_usd > 0.0)
    )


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
        """Global lock order step 1: always lock AiBudgetAccount before any reservation rows."""
        stmt = (
            pg_insert(AiBudgetAccount)
            .values(
                id=uuid.uuid4(),
                organization_id=organization_id,
                period_month=period_month,
                spent_usd=_ZERO_USD,
                reserved_usd=_ZERO_USD,
                spent_tokens=0,
                reserved_tokens=0,
                input_tokens=0,
                output_tokens=0,
                thinking_tokens=0,
                cache_read_tokens=0,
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
            acct.reserved_usd = max(
                _ZERO_USD,
                (_to_dec(acct.reserved_usd) - _to_dec(res.reserved_usd)).quantize(
                    _USD_QUANT, rounding=ROUND_HALF_UP
                ),
            )
            acct.reserved_tokens = max(0, int(acct.reserved_tokens) - int(res.reserved_tokens))
            res.status = "EXPIRED"
            res.settled_at = now_utc
            res.failure_reason = "Reservation TTL expired before settlement."
            expired_count += 1
        return expired_count

    async def _historical_max_tokens(
        self,
        *,
        organization_id: uuid.UUID,
        period_month: str,
        provider: str,
        model: str,
    ) -> int:
        val = (
            await self.session.execute(
                select(func.max(AiBudgetReservation.actual_tokens)).where(
                    AiBudgetReservation.organization_id == organization_id,
                    AiBudgetReservation.period_month == period_month,
                    AiBudgetReservation.provider_name == provider,
                    AiBudgetReservation.model_name == model,
                    AiBudgetReservation.status == "COMMITTED",
                )
            )
        ).scalar_one_or_none()
        return int(val or 0)

    def _apply_resolved_usage(
        self,
        *,
        acct: AiBudgetAccount,
        res: AiBudgetReservation,
        resolved: GatewayUsage,
        draft_id: uuid.UUID | None,
        now: datetime,
    ) -> None:
        acct.spent_tokens = int(acct.spent_tokens) + int(resolved.total_tokens)
        acct.input_tokens = int(acct.input_tokens) + int(resolved.input_tokens)
        acct.output_tokens = int(acct.output_tokens) + int(resolved.output_tokens)
        acct.thinking_tokens = int(acct.thinking_tokens) + int(resolved.thinking_tokens)
        acct.cache_read_tokens = int(acct.cache_read_tokens) + int(resolved.cache_read_tokens)
        acct.calls_count = int(acct.calls_count) + 1
        actual_usd_dec: Decimal | None = None
        if resolved.estimated_cost_usd is not None:
            actual_usd_dec = _to_dec(resolved.estimated_cost_usd)
            acct.spent_usd = (_to_dec(acct.spent_usd) + actual_usd_dec).quantize(
                _USD_QUANT, rounding=ROUND_HALF_UP
            )
        if resolved.cost_status == "unavailable":
            acct.unknown_cost_calls = int(acct.unknown_cost_calls) + 1

        res.status = "COMMITTED"
        if draft_id is not None:
            res.draft_id = draft_id
        res.actual_tokens = int(resolved.total_tokens)
        res.input_tokens = int(resolved.input_tokens)
        res.output_tokens = int(resolved.output_tokens)
        res.thinking_tokens = int(resolved.thinking_tokens)
        res.cache_read_tokens = int(resolved.cache_read_tokens)
        res.actual_usd = actual_usd_dec
        res.cost_status = resolved.cost_status
        res.settled_at = now

    async def reserve(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        conversation_id: uuid.UUID | None,
        provider: str,
        model: str,
        estimated_tokens: int | None = None,
        max_attempts: int = 1,
        ttl_seconds: int | None = None,
        ip_address: str | None = None,
        now_utc: datetime | None = None,
    ) -> AiBudgetReservation:
        """Atomically verify & lock budget/token envelope before calling an AI provider."""
        now = now_utc or datetime.now(UTC)
        period = current_utc_month(now)
        corr_id = correlation_id_ctx.get()
        attempts = max(1, int(max_attempts))

        initial_usd, envelope_cost_status, default_tokens = estimate_reservation_envelope_decimal(
            settings=self.settings,
            provider=provider,
            model=model,
            max_attempts=1,
        )

        # Positive USD budget requires known/configured valuation (or explicit free / local_free).
        if self.settings.AI_MONTHLY_BUDGET_USD > 0 and initial_usd is None:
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
                    'Configurez AI_MODEL_PRICING_JSON (ou "free": true) ou '
                    "AI_MONTHLY_TOKEN_LIMIT."
                ),
            )

        # Global lock order: account FIRST, then reservation rows.
        acct = await self._lock_account(organization_id, period)
        await self._expire_stale_reservations(acct=acct, now_utc=now)

        historical_max = await self._historical_max_tokens(
            organization_id=organization_id,
            period_month=period,
            provider=provider,
            model=model,
        )
        base_req_tokens = max(default_tokens, int(estimated_tokens or 0), historical_max)
        # Recompute final token & USD envelope from FINAL req_tokens AND max_attempts.
        recomputed_usd, envelope_cost_status, req_tokens = estimate_reservation_envelope_decimal(
            settings=self.settings,
            provider=provider,
            model=model,
            reserved_tokens=base_req_tokens,
            max_attempts=attempts,
        )
        effective_req_usd = recomputed_usd if recomputed_usd is not None else _ZERO_USD
        budget_limit_dec = _to_dec(self.settings.AI_MONTHLY_BUDGET_USD)

        if budget_limit_dec > _ZERO_USD:
            projected_usd = _to_dec(acct.spent_usd) + _to_dec(acct.reserved_usd) + effective_req_usd
            if projected_usd > budget_limit_dec:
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
                        "spent_usd": float(_to_dec(acct.spent_usd)),
                        "reserved_usd": float(_to_dec(acct.reserved_usd)),
                        "requested_envelope_usd": float(effective_req_usd),
                        "max_attempts": attempts,
                        "monthly_budget_usd": float(budget_limit_dec),
                    },
                )
                await self.session.commit()
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Budget mensuel AI Gateway insuffisant "
                        f"({float(_to_dec(acct.spent_usd)):.4f} dépensé + "
                        f"{float(_to_dec(acct.reserved_usd)):.4f} réservé / "
                        f"{float(budget_limit_dec):.2f} USD)."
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
                        "max_attempts": attempts,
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

        acct.reserved_usd = (_to_dec(acct.reserved_usd) + effective_req_usd).quantize(
            _USD_QUANT, rounding=ROUND_HALF_UP
        )
        acct.reserved_tokens = int(acct.reserved_tokens) + req_tokens

        effective_ttl = max(
            int(self.settings.AI_RESERVATION_TTL_SECONDS),
            int(ttl_seconds or 0),
        )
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
            input_tokens=0,
            output_tokens=0,
            thinking_tokens=0,
            cache_read_tokens=0,
            cost_status=envelope_cost_status,
            expires_at=now + timedelta(seconds=effective_ttl),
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
                "reserved_usd": float(effective_req_usd),
                "reserved_tokens": req_tokens,
                "max_attempts": attempts,
                "cost_status": envelope_cost_status,
                "ttl_seconds": effective_ttl,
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
        commit: bool = True,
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

        # Global lock order: lookup (non-locking) -> lock account FIRST -> lock reservation.
        meta = (
            await self.session.execute(
                select(
                    AiBudgetReservation.organization_id,
                    AiBudgetReservation.period_month,
                ).where(AiBudgetReservation.id == reservation_id)
            )
        ).one_or_none()
        if meta is None:
            return resolved

        org_id, period_month = meta
        acct = await self._lock_account(org_id, period_month)
        res = (
            await self.session.execute(
                select(AiBudgetReservation)
                .where(AiBudgetReservation.id == reservation_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if res is None:
            return resolved

        now = datetime.now(UTC)
        prior_status = res.status

        if prior_status == "COMMITTED":
            return resolved

        if prior_status == "RELEASED" and not _has_reported_usage(resolved):
            return resolved

        if prior_status == "RESERVED":
            acct.reserved_usd = max(
                _ZERO_USD,
                (_to_dec(acct.reserved_usd) - _to_dec(res.reserved_usd)).quantize(
                    _USD_QUANT, rounding=ROUND_HALF_UP
                ),
            )
            acct.reserved_tokens = max(0, int(acct.reserved_tokens) - int(res.reserved_tokens))
        elif prior_status in {"EXPIRED", "RELEASED"}:
            logger.warning(
                "Late AI budget settlement for reservation %s in status %s (tokens=%s, usd=%s).",
                res.id,
                prior_status,
                resolved.total_tokens,
                resolved.estimated_cost_usd,
            )

        self._apply_resolved_usage(
            acct=acct,
            res=res,
            resolved=resolved,
            draft_id=draft_id,
            now=now,
        )
        action_name = (
            "awa.llm.budget_late_settlement"
            if prior_status in {"EXPIRED", "RELEASED"}
            else "awa.llm.budget_committed"
        )
        await self.audit.record(
            actor_user_id=res.user_id,
            actor_type="user" if res.user_id else "system",
            action=action_name,
            target_type="ai_budget_reservation",
            target_id=str(res.id),
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={
                "period_month": res.period_month,
                "prior_status": prior_status,
                "actual_tokens": resolved.total_tokens,
                "input_tokens": resolved.input_tokens,
                "output_tokens": resolved.output_tokens,
                "thinking_tokens": resolved.thinking_tokens,
                "cache_read_tokens": resolved.cache_read_tokens,
                "reserved_tokens": int(res.reserved_tokens),
                "overrun_tokens": max(0, int(resolved.total_tokens) - int(res.reserved_tokens)),
                "actual_usd": resolved.estimated_cost_usd,
                "cost_status": resolved.cost_status,
            },
        )
        if commit:
            await self.session.commit()
        else:
            await self.session.flush()
        return resolved

    async def release_reservation(
        self,
        *,
        reservation_id: uuid.UUID,
        reason: str,
        partial_usage: dict[str, Any] | GatewayUsage | None = None,
        provider: str | None = None,
        model: str | None = None,
        commit: bool = True,
    ) -> GatewayUsage | None:
        """Release a reserved envelope on error/timeout while still billing any consumed usage."""
        # Global lock order: lookup (non-locking) -> lock account FIRST -> lock reservation.
        meta = (
            await self.session.execute(
                select(
                    AiBudgetReservation.organization_id,
                    AiBudgetReservation.period_month,
                ).where(AiBudgetReservation.id == reservation_id)
            )
        ).one_or_none()
        if meta is None:
            return None

        org_id, period_month = meta
        acct = await self._lock_account(org_id, period_month)
        res = (
            await self.session.execute(
                select(AiBudgetReservation)
                .where(AiBudgetReservation.id == reservation_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if res is None:
            return None

        now = datetime.now(UTC)
        resolved: GatewayUsage | None = None
        if partial_usage is not None:
            parsed = (
                partial_usage
                if isinstance(partial_usage, GatewayUsage)
                else GatewayUsage.model_validate(partial_usage or {})
            )
            if _has_reported_usage(parsed):
                resolved = resolve_usage_cost(
                    settings=self.settings,
                    provider=provider or res.provider_name,
                    model=model or res.model_name,
                    usage=parsed,
                )

        prior_status = res.status
        if prior_status == "COMMITTED":
            return resolved

        if prior_status == "RESERVED":
            acct.reserved_usd = max(
                _ZERO_USD,
                (_to_dec(acct.reserved_usd) - _to_dec(res.reserved_usd)).quantize(
                    _USD_QUANT, rounding=ROUND_HALF_UP
                ),
            )
            acct.reserved_tokens = max(0, int(acct.reserved_tokens) - int(res.reserved_tokens))
        elif resolved is None:
            return None

        res.failure_reason = reason[:500]
        if resolved is not None:
            if prior_status in {"EXPIRED", "RELEASED"}:
                logger.warning(
                    "Billing partial usage on reservation %s after status %s (tokens=%s, usd=%s).",
                    res.id,
                    prior_status,
                    resolved.total_tokens,
                    resolved.estimated_cost_usd,
                )
            self._apply_resolved_usage(
                acct=acct,
                res=res,
                resolved=resolved,
                draft_id=None,
                now=now,
            )
            await self.audit.record(
                actor_user_id=res.user_id,
                actor_type="user" if res.user_id else "system",
                action="awa.llm.budget_released_with_usage",
                target_type="ai_budget_reservation",
                target_id=str(res.id),
                status="success",
                correlation_id=correlation_id_ctx.get(),
                details={
                    "period_month": res.period_month,
                    "prior_status": prior_status,
                    "released_usd": float(_to_dec(res.reserved_usd)),
                    "released_tokens": int(res.reserved_tokens),
                    "actual_tokens": resolved.total_tokens,
                    "input_tokens": resolved.input_tokens,
                    "output_tokens": resolved.output_tokens,
                    "thinking_tokens": resolved.thinking_tokens,
                    "cache_read_tokens": resolved.cache_read_tokens,
                    "actual_usd": resolved.estimated_cost_usd,
                    "cost_status": resolved.cost_status,
                    "reason": res.failure_reason,
                },
            )
        else:
            res.status = "RELEASED"
            res.settled_at = now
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
                    "released_usd": float(_to_dec(res.reserved_usd)),
                    "released_tokens": int(res.reserved_tokens),
                    "reason": res.failure_reason,
                },
            )

        if commit:
            await self.session.commit()
        else:
            await self.session.flush()
        return resolved

    async def get_monthly_status(
        self,
        *,
        organization_id: uuid.UUID,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Read-only summary of monthly usage, active reservations, and cost availability."""
        now = now_utc or datetime.now(UTC)
        period = current_utc_month(now)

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
                    func.coalesce(func.sum(AiBudgetReservation.reserved_usd), _ZERO_USD),
                    func.coalesce(func.sum(AiBudgetReservation.reserved_tokens), 0),
                ).where(
                    AiBudgetReservation.organization_id == organization_id,
                    AiBudgetReservation.period_month == period,
                    AiBudgetReservation.status == "RESERVED",
                    AiBudgetReservation.expires_at > now,
                )
            )
        ).one()
        active_reserved_usd = float(_to_dec(active_res_rows[0]))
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

        # Single consistent source of truth: AiBudgetAccount (UTC period_month).
        in_tokens = int(acct.input_tokens) if acct else 0
        out_tokens = int(acct.output_tokens) if acct else 0
        thinking_tokens = int(acct.thinking_tokens) if acct else 0
        cache_read_tokens = int(acct.cache_read_tokens) if acct else 0
        calls_count = int(acct.calls_count) if acct else 0
        total_tokens = int(acct.spent_tokens) if acct else 0
        unknown_cost_calls = int(acct.unknown_cost_calls) if acct else 0
        known_usd = float(_to_dec(acct.spent_usd)) if acct else 0.0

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

        has_hard_limit = (
            float(self.settings.AI_MONTHLY_BUDGET_USD) > 0.0
            or int(self.settings.AI_MONTHLY_TOKEN_LIMIT) > 0
        )
        warning = (
            None
            if has_hard_limit
            else (
                "Aucun plafond mensuel actif (AI_MONTHLY_BUDGET_USD=0 et "
                "AI_MONTHLY_TOKEN_LIMIT=0)."
            )
        )

        return {
            "period_month": period,
            "calls_count": calls_count,
            "input_tokens": in_tokens,
            "output_tokens": out_tokens,
            "thinking_tokens": thinking_tokens,
            "cache_read_tokens": cache_read_tokens,
            "total_tokens": total_tokens,
            "reserved_tokens": active_reserved_tokens,
            "reserved_usd": active_reserved_usd,
            "estimated_cost_usd": cost_usd,
            "cost_status": overall,
            "unknown_cost_calls": unknown_cost_calls,
            "has_hard_limit": has_hard_limit,
            "warning": warning,
        }
