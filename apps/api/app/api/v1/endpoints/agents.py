from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.organization import AgentSummary, AgentUpdateRequest
from app.services.organization_service import OrganizationService

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("", response_model=list[AgentSummary])
async def list_agents(
    current_user: Annotated[User, Depends(require_permission("agent:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    department_slug: Annotated[str | None, Query()] = None,
    phase: Annotated[int | None, Query(ge=1, le=2)] = None,
    is_enabled: Annotated[bool | None, Query()] = None,
) -> list[AgentSummary]:
    """List all 23 agents (5 Phase 1 leads + 18 disabled Phase 2 specialists)."""
    service = OrganizationService(session=session)
    return await service.list_agents(
        actor=current_user,
        department_slug=department_slug,
        phase=phase,
        is_enabled=is_enabled,
    )


@router.get("/{agent_id}", response_model=AgentSummary)
async def get_agent_detail(
    agent_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("agent:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AgentSummary:
    """Return full agent sheet including responsibilities, exclusions, and governance rules."""
    service = OrganizationService(session=session)
    return await service.get_agent_detail(agent_id, actor=current_user)


@router.patch("/{agent_id}", response_model=AgentSummary)
async def update_agent(
    agent_id: uuid.UUID,
    payload: AgentUpdateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("agent:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AgentSummary:
    """Update authorized agent metadata while enforcing governance locks."""
    service = OrganizationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.update_agent(
        agent_id=agent_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )
