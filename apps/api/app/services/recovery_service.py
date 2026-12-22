from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import correlation_id_ctx
from app.database.models.ai_budget import AiBudgetAccount, AiBudgetReservation
from app.database.models.collaboration import ResourceLock
from app.database.models.event import EventOutbox
from app.database.models.mission import Mission
from app.database.models.runtime_session import RuntimeSession
from app.modules.events.event_manager import persist_event
from app.repositories.audit_repository import AuditRepository


def _is_pid_alive(pid: int | None) -> bool:
    """Return True if a local process with the given PID appears alive."""
    if pid is None or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class RecoveryService:
    """Provides collaborative resource locking and crash-recovery scanning."""

    def __init__(self, *, session: AsyncSession) -> None:
        self.session = session
        self.audit = AuditRepository(session)

    async def acquire_resource_lock(
        self,
        *,
        organization_id: uuid.UUID,
        mission_id: uuid.UUID,
        resource_key: str,
        agent_id: uuid.UUID,
        ttl_seconds: int = 120,
    ) -> ResourceLock:
        """Acquire an exclusive lock on a resource for an agent; reject concurrent writers."""
        now = datetime.now(UTC)
        await self.session.execute(
            delete(ResourceLock).where(
                ResourceLock.organization_id == organization_id,
                ResourceLock.resource_key == resource_key,
                ResourceLock.expires_at <= now,
            )
        )
        existing = (
            await self.session.execute(
                select(ResourceLock)
                .where(
                    ResourceLock.organization_id == organization_id,
                    ResourceLock.resource_key == resource_key,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if existing is not None:
            if existing.holder_agent_id != agent_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Ressource '{resource_key}' déjà verrouillée par un autre agent.",
                )
            existing.expires_at = now + timedelta(seconds=ttl_seconds)
            existing.mission_id = mission_id
            await self.session.flush()
            return existing

        lock = ResourceLock(
            organization_id=organization_id,
            mission_id=mission_id,
            resource_key=resource_key,
            holder_agent_id=agent_id,
            expires_at=now + timedelta(seconds=ttl_seconds),
        )
        try:
            async with self.session.begin_nested():
                self.session.add(lock)
                await self.session.flush()
        except IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Conflit de verrouillage sur la ressource '{resource_key}'.",
            ) from exc
        return lock

    async def release_resource_lock(
        self,
        *,
        organization_id: uuid.UUID,
        resource_key: str,
        agent_id: uuid.UUID,
    ) -> bool:
        res = await self.session.execute(
            delete(ResourceLock).where(
                ResourceLock.organization_id == organization_id,
                ResourceLock.resource_key == resource_key,
                ResourceLock.holder_agent_id == agent_id,
            )
        )
        await self.session.flush()
        return bool(res.rowcount and res.rowcount > 0)

    async def reconcile_after_restart(
        self,
        *,
        organization_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Identify interrupted sessions & missions after restart without auto-retrying."""
        now = datetime.now(UTC)
        stale_sessions = list(
            (
                await self.session.execute(
                    select(RuntimeSession).where(
                        RuntimeSession.organization_id == organization_id,
                        RuntimeSession.lifecycle_state.in_(["STARTING", "RUNNING", "PAUSED"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        recovered_session_ids: list[str] = []
        skipped_active_session_ids: list[str] = []
        affected_mission_ids: set[uuid.UUID] = set()
        for rs in stale_sessions:
            if _is_pid_alive(rs.process_pid):
                skipped_active_session_ids.append(str(rs.id))
                continue
            rs.lifecycle_state = "FAILED"
            rs.status = "failed"
            rs.termination_reason = "recovered_after_restart"
            rs.error_code = "PROCESS_INTERRUPTED_ON_RESTART"
            rs.completed_at = now
            recovered_session_ids.append(str(rs.id))
            if rs.mission_id is not None:
                affected_mission_ids.add(rs.mission_id)

        interrupted_missions = list(
            (
                await self.session.execute(
                    select(Mission).where(
                        Mission.organization_id == organization_id,
                        Mission.execution_readiness.in_(["preparing", "executing"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        for m in interrupted_missions:
            affected_mission_ids.add(m.id)
            m.execution_readiness = "requires_intervention"

        expired_lock_res = await self.session.execute(
            delete(ResourceLock).where(
                ResourceLock.organization_id == organization_id,
                ResourceLock.expires_at <= now,
            )
        )
        released_expired_locks = int(expired_lock_res.rowcount or 0)

        stale_reservations = list(
            (
                await self.session.execute(
                    select(AiBudgetReservation)
                    .where(
                        AiBudgetReservation.organization_id == organization_id,
                        AiBudgetReservation.status == "RESERVED",
                        AiBudgetReservation.expires_at <= now,
                    )
                    .with_for_update()
                )
            )
            .scalars()
            .all()
        )
        expired_budget_reservations = 0
        if stale_reservations:
            periods = sorted({res.period_month for res in stale_reservations})
            accounts = {
                acct.period_month: acct
                for acct in (
                    await self.session.execute(
                        select(AiBudgetAccount)
                        .where(
                            AiBudgetAccount.organization_id == organization_id,
                            AiBudgetAccount.period_month.in_(periods),
                        )
                        .with_for_update()
                    )
                )
                .scalars()
                .all()
            }
            for res in stale_reservations:
                acct = accounts.get(res.period_month)
                if acct is not None:
                    acct.reserved_usd = max(
                        0.0, round(float(acct.reserved_usd) - float(res.reserved_usd), 6)
                    )
                    acct.reserved_tokens = max(
                        0, int(acct.reserved_tokens) - int(res.reserved_tokens)
                    )
                res.status = "EXPIRED"
                res.settled_at = now
                res.failure_reason = "Reservation TTL expired during restart recovery."
                expired_budget_reservations += 1

        if affected_mission_ids:
            await persist_event(
                self.session,
                event_type="system.health_changed",
                aggregate_type="organization",
                aggregate_id=str(organization_id),
                organization_id=organization_id,
                payload={
                    "status": "recovery_scan",
                    "recovered_sessions": len(recovered_session_ids),
                    "missions_needing_intervention": [str(mid) for mid in affected_mission_ids],
                },
            )

        outbox_rows = list(
            (
                await self.session.execute(
                    select(EventOutbox.status).where(
                        EventOutbox.organization_id == organization_id,
                        EventOutbox.status.in_(["pending", "failed"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        pending_outbox_count = sum(1 for s in outbox_rows if s == "pending")
        failed_outbox_count = sum(1 for s in outbox_rows if s == "failed")

        await self.audit.record(
            organization_id=organization_id,
            actor_type="system",
            action="system.recovery.reconciled",
            target_type="organization",
            target_id=str(organization_id),
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={
                "recovered_sessions": len(recovered_session_ids),
                "skipped_active_sessions": len(skipped_active_session_ids),
                "missions_needing_intervention": len(affected_mission_ids),
                "released_expired_locks": released_expired_locks,
                "expired_budget_reservations": expired_budget_reservations,
                "pending_outbox_count": pending_outbox_count,
                "failed_outbox_count": failed_outbox_count,
            },
        )
        await self.session.flush()
        return {
            "organization_id": str(organization_id),
            "recovered_session_ids": recovered_session_ids,
            "skipped_active_session_ids": skipped_active_session_ids,
            "missions_needing_intervention": [str(mid) for mid in sorted(affected_mission_ids)],
            "released_expired_locks": released_expired_locks,
            "expired_budget_reservations": expired_budget_reservations,
            "pending_outbox_count": pending_outbox_count,
            "failed_outbox_count": failed_outbox_count,
        }
