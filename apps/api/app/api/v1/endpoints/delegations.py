from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.phase5 import (
    AssignmentCancelRequest,
    AssignmentCreateRequest,
    AssignmentListResponse,
    AssignmentReassignRequest,
    TaskAssignmentItem,
)
from app.services.delegation_service import DelegationService

router = APIRouter(prefix="/assignments", tags=["delegations"])


@router.get("", response_model=AssignmentListResponse)
async def list_assignments(
    current_user: Annotated[User, Depends(require_permission("delegation:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    mission_id: Annotated[uuid.UUID | None, Query()] = None,
    agent_id: Annotated[uuid.UUID | None, Query()] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AssignmentListResponse:
    """List paginated task assignments with filters."""
    service = DelegationService(session=session)
    return await service.list_assignments(
        actor=current_user,
        mission_id=mission_id,
        agent_id=agent_id,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=TaskAssignmentItem, status_code=status.HTTP_201_CREATED)
async def assign_task(
    payload: AssignmentCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("delegation:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TaskAssignmentItem:
    """Assign or reassign a mission to a validated Phase 1 responsible lead."""
    service = DelegationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.assign(payload=payload, actor=current_user, ip_address=client_ip)


@router.get("/missions/{mission_id}/history", response_model=AssignmentListResponse)
async def assignment_history(
    mission_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("delegation:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AssignmentListResponse:
    """Return the complete assignment history for one mission."""
    service = DelegationService(session=session)
    return await service.history(mission_id=mission_id, actor=current_user)


@router.post("/missions/{mission_id}/reassign", response_model=TaskAssignmentItem)
async def reassign_task(
    mission_id: uuid.UUID,
    payload: AssignmentReassignRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("delegation:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TaskAssignmentItem:
    """Reassign a mission; sensitive cross-department changes require CEO confirmation."""
    service = DelegationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.reassign(
        mission_id=mission_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )


@router.post("/{assignment_id}/cancel", response_model=TaskAssignmentItem)
async def cancel_assignment(
    assignment_id: uuid.UUID,
    payload: AssignmentCancelRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("delegation:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TaskAssignmentItem:
    """Cancel an active assignment while keeping the append-only history."""
    service = DelegationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.cancel_assignment(
        assignment_id=assignment_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )
