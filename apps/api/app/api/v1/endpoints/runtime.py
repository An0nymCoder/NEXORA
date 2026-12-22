from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.runtime import RuntimeSessionSummary, RuntimeStatusResponse
from app.services.runtime_service import RuntimeService

router = APIRouter(prefix="/runtime", tags=["runtime"])


@router.get("/status", response_model=RuntimeStatusResponse)
async def get_runtime_status(
    _current_user: Annotated[User, Depends(require_permission("runtime:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RuntimeStatusResponse:
    """Return read-only governance status of the Antigravity runtime configuration."""
    service = RuntimeService(session=session, settings=settings)
    return service.get_read_only_status()


@router.get("/sessions", response_model=list[RuntimeSessionSummary])
async def list_runtime_sessions(
    current_user: Annotated[User, Depends(require_permission("runtime:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    mission_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[RuntimeSessionSummary]:
    """List persisted PostgreSQL runtime execution traces."""
    service = RuntimeService(session=session, settings=settings)
    return await service.list_sessions(
        actor=current_user, mission_id=mission_id, limit=limit
    )
