from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.modules.phase5.access import accessible_organization_ids
from app.schemas.audit import AuditLogListResponse
from app.services.audit_service import AuditService

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("", response_model=AuditLogListResponse)
async def list_audit_logs(
    current_user: Annotated[User, Depends(require_permission("audit:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    action: Annotated[str | None, Query()] = None,
    target_type: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    actor_user_id: Annotated[uuid.UUID | None, Query()] = None,
    correlation_id: Annotated[str | None, Query()] = None,
    date_from: Annotated[datetime | None, Query()] = None,
    date_to: Annotated[datetime | None, Query()] = None,
) -> AuditLogListResponse:
    """Query paginated, filterable security and governance audit logs."""
    allowed_org_ids = await accessible_organization_ids(session, current_user)
    service = AuditService(session=session)
    return await service.list_audit_logs(
        page=page,
        page_size=page_size,
        action=action,
        target_type=target_type,
        status=status,
        actor_user_id=actor_user_id,
        organization_ids=allowed_org_ids,
        correlation_id=correlation_id,
        date_from=date_from,
        date_to=date_to,
    )
