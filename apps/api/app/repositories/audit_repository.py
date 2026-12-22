from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import redact_sensitive
from app.database.models.audit_log import AuditLog


class AuditRepository:
    """Append-only repository for security audit logs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def record(
        self,
        *,
        action: str,
        target_type: str,
        target_id: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        organization_id: uuid.UUID | None = None,
        actor_type: str = "user",
        status: str = "success",
        correlation_id: str | None = None,
        ip_address: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_user_id=actor_user_id,
            organization_id=organization_id,
            actor_type=actor_type,
            action=action,
            target_type=target_type,
            target_id=target_id,
            status=status,
            correlation_id=correlation_id,
            ip_address=ip_address,
            details=redact_sensitive(details or {}),
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def list_logs(
        self,
        *,
        page: int = 1,
        page_size: int = 25,
        action: str | None = None,
        target_type: str | None = None,
        status: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        organization_ids: set[uuid.UUID] | list[uuid.UUID] | None = None,
        correlation_id: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> tuple[list[AuditLog], int]:
        stmt = select(AuditLog)
        count_stmt = select(func.count()).select_from(AuditLog)

        filters = []
        if organization_ids is not None:
            allowed = list(organization_ids)
            if not allowed:
                return [], 0
            filters.append(AuditLog.organization_id.in_(allowed))
        if action:
            filters.append(AuditLog.action.ilike(f"%{action.strip()}%"))
        if target_type:
            filters.append(AuditLog.target_type == target_type.strip())
        if status:
            filters.append(AuditLog.status == status.strip())
        if actor_user_id:
            filters.append(AuditLog.actor_user_id == actor_user_id)
        if correlation_id:
            filters.append(AuditLog.correlation_id == correlation_id.strip())
        if date_from:
            filters.append(AuditLog.created_at >= date_from)
        if date_to:
            filters.append(AuditLog.created_at <= date_to)

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total_res = await self.session.execute(count_stmt)
        total = int(total_res.scalar_one())

        offset = (page - 1) * page_size
        stmt = stmt.order_by(AuditLog.created_at.desc()).offset(offset).limit(page_size)
        rows = await self.session.execute(stmt)
        return list(rows.scalars().all()), total
