from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.virtual_office import (
    VirtualAgentDetail,
    VirtualAgentMessageCreateRequest,
    VirtualAgentRepresentation,
    VirtualAgentThreadResponse,
    VirtualDepartmentSummary,
    VirtualMeetingRoom,
    VirtualOfficeActivityResponse,
    VirtualOfficeOverview,
)
from app.services.virtual_office_service import VirtualOfficeService

router = APIRouter(prefix="/virtual-office", tags=["virtual-office"])


@router.get("/overview", response_model=VirtualOfficeOverview)
async def virtual_office_overview(
    current_user: Annotated[User, Depends(require_permission("supervision:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VirtualOfficeOverview:
    svc = VirtualOfficeService(session=session, settings=settings)
    return await svc.overview(actor=current_user)


@router.get("/departments", response_model=list[VirtualDepartmentSummary])
async def virtual_office_departments(
    current_user: Annotated[User, Depends(require_permission("supervision:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[VirtualDepartmentSummary]:
    svc = VirtualOfficeService(session=session, settings=settings)
    return await svc.list_departments(actor=current_user)


@router.get("/agents", response_model=list[VirtualAgentRepresentation])
async def virtual_office_agents(
    current_user: Annotated[User, Depends(require_permission("supervision:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[VirtualAgentRepresentation]:
    svc = VirtualOfficeService(session=session, settings=settings)
    return await svc.list_agents(actor=current_user)


@router.get("/agents/{agent_id}", response_model=VirtualAgentDetail)
async def virtual_office_agent_detail(
    agent_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("supervision:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VirtualAgentDetail:
    svc = VirtualOfficeService(session=session, settings=settings)
    return await svc.get_agent_detail(actor=current_user, agent_id=agent_id)


@router.get("/agents/{agent_id}/messages", response_model=VirtualAgentThreadResponse)
async def virtual_office_agent_messages(
    agent_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("communication:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VirtualAgentThreadResponse:
    svc = VirtualOfficeService(session=session, settings=settings)
    return await svc.get_agent_thread(actor=current_user, agent_id=agent_id)


@router.post("/agents/{agent_id}/messages", response_model=VirtualAgentThreadResponse)
async def virtual_office_send_agent_message(
    agent_id: uuid.UUID,
    payload: VirtualAgentMessageCreateRequest,
    current_user: Annotated[User, Depends(require_permission("communication:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VirtualAgentThreadResponse:
    svc = VirtualOfficeService(session=session, settings=settings)
    return await svc.send_agent_message(
        actor=current_user, agent_id=agent_id, content=payload.content
    )


@router.get("/rooms", response_model=list[VirtualMeetingRoom])
async def virtual_office_rooms(
    current_user: Annotated[User, Depends(require_permission("supervision:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[VirtualMeetingRoom]:
    svc = VirtualOfficeService(session=session, settings=settings)
    return await svc.list_rooms(actor=current_user)


@router.get("/activity", response_model=VirtualOfficeActivityResponse)
async def virtual_office_activity(
    current_user: Annotated[User, Depends(require_permission("supervision:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> VirtualOfficeActivityResponse:
    svc = VirtualOfficeService(session=session, settings=settings)
    return await svc.activity(actor=current_user, limit=limit)
