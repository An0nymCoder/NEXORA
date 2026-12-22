from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.organization import (
    OrganizationOverviewResponse,
    OrganizationSummary,
    OrganizationUpdateRequest,
)
from app.services.organization_service import OrganizationService

router = APIRouter(prefix="/organization", tags=["organization"])


@router.get("/overview", response_model=OrganizationOverviewResponse)
async def get_organization_overview(
    current_user: Annotated[User, Depends(require_permission("org:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OrganizationOverviewResponse:
    """Return real persisted organization, departments, and Phase 1/2 agent catalog."""
    service = OrganizationService(session=session)
    return await service.get_overview(actor=current_user)


@router.patch("", response_model=OrganizationSummary)
async def update_organization(
    payload: OrganizationUpdateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("org:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> OrganizationSummary:
    """Update authorized organization metadata (CEO only, audited + SSE event)."""
    service = OrganizationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.update_organization(
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )
