from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.phase5 import (
    GovernanceDecisionRequest,
    GovernanceDecisionResponse,
    GovernanceListResponse,
    MissionActionRequest,
    MissionActionResponse,
)
from app.services.governance_service import GovernanceService

router = APIRouter(prefix="/governance", tags=["governance"])


@router.get("/requests", response_model=GovernanceListResponse)
async def list_governance_requests(
    current_user: Annotated[User, Depends(require_permission("governance:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    request_type: Annotated[str | None, Query()] = None,
    mission_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> GovernanceListResponse:
    """List governance approval requests including refusals and history."""
    service = GovernanceService(session=session)
    return await service.list_requests(
        actor=current_user,
        status_filter=status_filter,
        request_type=request_type,
        mission_id=mission_id,
        page=page,
        page_size=page_size,
    )


@router.post("/requests/{request_id}/decision", response_model=GovernanceDecisionResponse)
async def decide_governance_request(
    request_id: uuid.UUID,
    payload: GovernanceDecisionRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> GovernanceDecisionResponse:
    """CEO approval or refusal of a pending collaboration/reassignment request."""
    service = GovernanceService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.decide(
        request_id=request_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )


@router.post("/missions/{mission_id}/block", response_model=MissionActionResponse)
async def block_mission(
    mission_id: uuid.UUID,
    payload: MissionActionRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionActionResponse:
    """CEO block of a mission (preparation state only, no execution)."""
    service = GovernanceService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.block_mission(
        mission_id=mission_id, payload=payload, actor=current_user, ip_address=client_ip
    )


@router.post("/missions/{mission_id}/unblock", response_model=MissionActionResponse)
async def unblock_mission(
    mission_id: uuid.UUID,
    payload: MissionActionRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionActionResponse:
    """CEO unblock toward queued preparation state; never launches execution."""
    service = GovernanceService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.unblock_mission(
        mission_id=mission_id, payload=payload, actor=current_user, ip_address=client_ip
    )


@router.post("/missions/{mission_id}/cancel", response_model=MissionActionResponse)
async def cancel_mission(
    mission_id: uuid.UUID,
    payload: MissionActionRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionActionResponse:
    """CEO cancellation of a mission with full audit and workflow synchronization."""
    service = GovernanceService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.cancel_mission(
        mission_id=mission_id, payload=payload, actor=current_user, ip_address=client_ip
    )
