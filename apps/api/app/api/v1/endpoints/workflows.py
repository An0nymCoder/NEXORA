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
    WorkflowDetail,
    WorkflowListResponse,
    WorkflowStepItem,
    WorkflowStepTransitionRequest,
    WorkflowStepTransitionResponse,
    WorkflowTransitionItem,
)
from app.services.workflow_service import WorkflowService

router = APIRouter(prefix="/workflows", tags=["workflows"])


@router.get("", response_model=WorkflowListResponse)
async def list_workflows(
    current_user: Annotated[User, Depends(require_permission("workflow:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    mission_id: Annotated[uuid.UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> WorkflowListResponse:
    """List persisted workflow instances and preparation progress."""
    service = WorkflowService(session=session)
    return await service.list_workflows(
        actor=current_user,
        status_filter=status_filter,
        mission_id=mission_id,
        page=page,
        page_size=page_size,
    )


@router.get("/{workflow_id}", response_model=WorkflowDetail)
async def get_workflow(
    workflow_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("workflow:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> WorkflowDetail:
    """Return workflow steps, dependencies, and transition history."""
    service = WorkflowService(session=session)
    return await service.get_workflow(workflow_id, actor=current_user)


@router.get("/{workflow_id}/steps", response_model=list[WorkflowStepItem])
async def list_workflow_steps(
    workflow_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("workflow:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[WorkflowStepItem]:
    """List ordered workflow steps (DAG waves, parallel flags, dependencies)."""
    service = WorkflowService(session=session)
    return await service.list_steps(workflow_id, actor=current_user)


@router.get("/{workflow_id}/transitions", response_model=list[WorkflowTransitionItem])
async def list_workflow_transitions(
    workflow_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("workflow:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[WorkflowTransitionItem]:
    """List audit transitions recorded for the workflow."""
    service = WorkflowService(session=session)
    return await service.list_transitions(workflow_id, actor=current_user)


@router.post(
    "/{workflow_id}/steps/{step_id}/transition",
    response_model=WorkflowStepTransitionResponse,
)
async def transition_workflow_step(
    workflow_id: uuid.UUID,
    step_id: uuid.UUID,
    payload: WorkflowStepTransitionRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("workflow:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WorkflowStepTransitionResponse:
    """Validate a preparation-only transition; execution states are always rejected."""
    service = WorkflowService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.transition_step(
        workflow_id=workflow_id,
        step_id=step_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )
