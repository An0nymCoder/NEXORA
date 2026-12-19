from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.phase5 import (
    OrchestrationCreateRequest,
    OrchestrationDetail,
    OrchestrationListResponse,
)
from app.services.orchestration_service import OrchestrationService

router = APIRouter(prefix="/orchestrations", tags=["orchestrations"])


@router.get("", response_model=OrchestrationListResponse)
async def list_orchestrations(
    current_user: Annotated[User, Depends(require_permission("orchestration:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    mission_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> OrchestrationListResponse:
    """List persisted orchestrations visible to the caller's organization."""
    service = OrchestrationService(session=session)
    return await service.list_orchestrations(
        actor=current_user,
        status_filter=status_filter,
        mission_id=mission_id,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=OrchestrationDetail)
async def initialize_orchestration(
    payload: OrchestrationCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("orchestration:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    idempotency_key_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> OrchestrationDetail:
    """Deterministically initialize an idempotent orchestration for an approved mission."""
    if payload.idempotency_key is None and idempotency_key_header:
        payload = payload.model_copy(update={"idempotency_key": idempotency_key_header.strip()})
    service = OrchestrationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.initialize_orchestration(
        payload=payload, actor=current_user, ip_address=client_ip
    )


@router.get("/mission/{mission_id}", response_model=OrchestrationDetail)
async def get_orchestration_by_mission(
    mission_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("orchestration:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OrchestrationDetail:
    """Return the orchestration associated with a root mission."""
    service = OrchestrationService(session=session)
    return await service.get_by_mission(mission_id, actor=current_user)


@router.get("/{orchestration_id}", response_model=OrchestrationDetail)
async def get_orchestration(
    orchestration_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("orchestration:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OrchestrationDetail:
    """Return orchestration details, tasks, waves, and readiness counters."""
    service = OrchestrationService(session=session)
    return await service.get_orchestration(orchestration_id, actor=current_user)


@router.post("/{orchestration_id}/recompute", response_model=OrchestrationDetail)
async def recompute_orchestration(
    orchestration_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("orchestration:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> OrchestrationDetail:
    """Deterministically recompute task readiness from PostgreSQL without executing tasks."""
    service = OrchestrationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.recompute_by_id(
        orchestration_id, actor=current_user, ip_address=client_ip
    )
