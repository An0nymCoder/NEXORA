from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.phase5 import (
    CollaborationCreateRequest,
    CollaborationListResponse,
    CollaborationRequestItem,
    CollaborationRespondRequest,
)
from app.services.collaboration_service import CollaborationService

router = APIRouter(prefix="/collaborations", tags=["collaborations"])


@router.get("", response_model=CollaborationListResponse)
async def list_collaborations(
    current_user: Annotated[User, Depends(require_permission("communication:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    mission_id: Annotated[uuid.UUID | None, Query()] = None,
    target_agent_id: Annotated[uuid.UUID | None, Query()] = None,
    requester_agent_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> CollaborationListResponse:
    """List collaboration requests with status and agent filters."""
    service = CollaborationService(session=session)
    return await service.list_collaborations(
        actor=current_user,
        status_filter=status_filter,
        mission_id=mission_id,
        target_agent_id=target_agent_id,
        requester_agent_id=requester_agent_id,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=CollaborationRequestItem, status_code=status.HTTP_201_CREATED)
async def create_collaboration(
    payload: CollaborationCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("collaboration:request"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CollaborationRequestItem:
    """Create a formal collaboration request; no LLM call or agent collaboration is started."""
    service = CollaborationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.create_collaboration(
        payload=payload, actor=current_user, ip_address=client_ip
    )


@router.get("/{collaboration_id}", response_model=CollaborationRequestItem)
async def get_collaboration(
    collaboration_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("communication:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CollaborationRequestItem:
    """Return one collaboration request and its governance linkage."""
    service = CollaborationService(session=session)
    return await service.get_collaboration(collaboration_id, actor=current_user)


class CollaborationCloseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["completed", "cancelled"] = "completed"
    reason: str = Field(default="Collaboration clôturée par le CEO.", min_length=2, max_length=2000)


@router.post("/{collaboration_id}/respond", response_model=CollaborationRequestItem)
async def respond_to_collaboration(
    collaboration_id: uuid.UUID,
    payload: CollaborationRespondRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("collaboration:respond"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CollaborationRequestItem:
    """Record an explicit accept/reject response (CEO validation enforced server-side)."""
    service = CollaborationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.respond(
        collaboration_id=collaboration_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )


@router.post("/{collaboration_id}/close", response_model=CollaborationRequestItem)
async def close_collaboration(
    collaboration_id: uuid.UUID,
    payload: CollaborationCloseRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CollaborationRequestItem:
    """CEO-only closure of an active collaboration as COMPLETED or CANCELLED."""
    service = CollaborationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.close_collaboration(
        collaboration_id=collaboration_id,
        outcome=payload.outcome,
        reason=payload.reason,
        actor=current_user,
        ip_address=client_ip,
    )
