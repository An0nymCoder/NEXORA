from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.audit_repository import AuditRepository
from app.schemas.audit import AuditLogItem, AuditLogListResponse


class AuditService:
    """Service for querying security and governance audit logs."""

    def __init__(self, session: AsyncSession) -> None:
        self.repo = AuditRepository(session)

    async def list_audit_logs(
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
    ) -> AuditLogListResponse:
        rows, total = await self.repo.list_logs(
            page=page,
            page_size=page_size,
            action=action,
            target_type=target_type,
            status=status,
            actor_user_id=actor_user_id,
            organization_ids=organization_ids,
            correlation_id=correlation_id,
            date_from=date_from,
            date_to=date_to,
        )
        return AuditLogListResponse(
            items=[AuditLogItem.model_validate(row) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        )
