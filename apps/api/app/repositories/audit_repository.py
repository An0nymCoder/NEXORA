from __future__ import annotations

import uuid
from typing import Any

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
        actor_type: str = "user",
        status: str = "success",
        correlation_id: str | None = None,
        ip_address: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_user_id=actor_user_id,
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
