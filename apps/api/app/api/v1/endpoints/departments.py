from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.organization import (
    DepartmentDetailResponse,
    DepartmentSummary,
    DepartmentUpdateRequest,
)
from app.services.organization_service import OrganizationService

router = APIRouter(prefix="/departments", tags=["departments"])


@router.get("", response_model=list[DepartmentSummary])
async def list_departments(
    current_user: Annotated[User, Depends(require_permission("department:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[DepartmentSummary]:
    """List all departments with operational flag, lead info, and agent counts."""
    service = OrganizationService(session=session)
    return await service.list_departments(actor=current_user)


@router.get("/{department_id}", response_model=DepartmentDetailResponse)
async def get_department_detail(
    department_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("department:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DepartmentDetailResponse:
    """Return full department details, lead, and attached Phase 1/2 agents."""
    service = OrganizationService(session=session)
    return await service.get_department_detail(department_id, actor=current_user)


@router.patch("/{department_id}", response_model=DepartmentDetailResponse)
async def update_department(
    department_id: uuid.UUID,
    payload: DepartmentUpdateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("department:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DepartmentDetailResponse:
    """Update authorized department metadata (CEO only, audited + SSE event)."""
    service = OrganizationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.update_department(
        department_id=department_id,
        payload=payload,
        actor=current_user,
        ip_address=client_ip,
    )


@router.delete("/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_department(
    department_id: uuid.UUID,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("department:delete"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    """Delete an operational department only if it has zero attached agents."""
    service = OrganizationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    await service.delete_department(
        department_id=department_id,
        actor=current_user,
        ip_address=client_ip,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
