from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.missions import (
    MissionCreateRequest,
    MissionDelegateRequest,
    MissionDependencyAddRequest,
    MissionDetailResponse,
    MissionListResponse,
    MissionLogCreateRequest,
    MissionSummary,
    MissionTransitionRequest,
)
from app.services.mission_service import MissionService

router = APIRouter(prefix="/missions", tags=["missions"])


@router.get("", response_model=MissionListResponse)
async def list_missions(
    _current_user: Annotated[User, Depends(require_permission("mission:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    department_slug: Annotated[str | None, Query()] = None,
    assigned_agent_slug: Annotated[str | None, Query()] = None,
    priority: Annotated[str | None, Query()] = None,
    conversation_id: Annotated[uuid.UUID | None, Query()] = None,
    parent_mission_id: Annotated[uuid.UUID | None, Query()] = None,
    include_subtasks: Annotated[bool, Query()] = True,
) -> MissionListResponse:
    """List missions with filters and real PostgreSQL status counts."""
    service = MissionService(session=session)
    return await service.list_missions(
        status_filter=status_filter,
        department_slug=department_slug,
        assigned_agent_slug=assigned_agent_slug,
        priority=priority,
        conversation_id=conversation_id,
        parent_mission_id=parent_mission_id,
        include_subtasks=include_subtasks,
    )


@router.post("", response_model=MissionSummary, status_code=status.HTTP_201_CREATED)
async def create_mission(
    payload: MissionCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("mission:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionSummary:
    """Create a mission or subtask assigned to a valid Phase 1 lead."""
    service = MissionService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.create_mission(
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )


@router.get("/{mission_id}", response_model=MissionDetailResponse)
async def get_mission_detail(
    mission_id: uuid.UUID,
    _current_user: Annotated[User, Depends(require_permission("mission:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> MissionDetailResponse:
    """Return full mission details, subtasks, dependencies, and execution logs."""
    service = MissionService(session=session)
    return await service.get_mission_detail(mission_id)


@router.post("/{mission_id}/transition", response_model=MissionDetailResponse)
async def transition_mission(
    mission_id: uuid.UUID,
    payload: MissionTransitionRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("mission:transition"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionDetailResponse:
    """Transition mission status through the validated state machine."""
    service = MissionService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.transition_mission(
        mission_id=mission_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )


@router.post("/{mission_id}/delegate", response_model=MissionDetailResponse)
async def delegate_mission(
    mission_id: uuid.UUID,
    payload: MissionDelegateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("mission:delegate"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionDetailResponse:
    """Delegate a mission strictly within the Phase 1 lead hierarchy."""
    service = MissionService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.delegate_mission(
        mission_id=mission_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )


@router.post("/{mission_id}/logs", response_model=MissionDetailResponse)
async def add_mission_log(
    mission_id: uuid.UUID,
    payload: MissionLogCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("mission:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionDetailResponse:
    """Record a progress update, comment, report, error, or deliverable reference."""
    service = MissionService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.add_mission_log(
        mission_id=mission_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )


@router.post("/{mission_id}/dependencies", response_model=MissionDetailResponse)
async def add_mission_dependency(
    mission_id: uuid.UUID,
    payload: MissionDependencyAddRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("mission:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionDetailResponse:
    """Add a prerequisite mission dependency after DAG cycle validation."""
    service = MissionService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.add_dependency(
        mission_id=mission_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )
