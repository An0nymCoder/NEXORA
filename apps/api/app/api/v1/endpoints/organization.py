from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.dependencies import get_current_user
from app.schemas.organization import OrganizationOverviewResponse
from app.services.organization_service import OrganizationService

router = APIRouter(prefix="/organization", tags=["organization"])


@router.get("/overview", response_model=OrganizationOverviewResponse)
async def get_organization_overview(
    _current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OrganizationOverviewResponse:
    """Return real persisted organization, departments, and Phase 1 lead agents."""
    service = OrganizationService(session=session)
    return await service.get_overview()
