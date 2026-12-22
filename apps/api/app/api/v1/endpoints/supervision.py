from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.phase5 import SupervisionAgentsResponse, SupervisionOverview
from app.services.supervision_service import SupervisionService

router = APIRouter(prefix="/supervision", tags=["supervision"])


@router.get("/overview", response_model=SupervisionOverview)
async def supervision_overview(
    current_user: Annotated[User, Depends(require_permission("supervision:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SupervisionOverview:
    """CEO overview computed from PostgreSQL facts (missions, workflows, governance, events)."""
    service = SupervisionService(session=session, settings=settings)
    return await service.overview(actor=current_user)


@router.get("/agents", response_model=SupervisionAgentsResponse)
async def supervision_agents(
    current_user: Annotated[User, Depends(require_permission("supervision:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SupervisionAgentsResponse:
    """Supervise active Phase 1 leads only; Phase 2 specialists stay disabled."""
    service = SupervisionService(session=session, settings=settings)
    return await service.agents(actor=current_user)
