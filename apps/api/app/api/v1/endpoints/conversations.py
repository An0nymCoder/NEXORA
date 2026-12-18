from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.conversations import (
    ConversationCreateRequest,
    ConversationMessageCreateRequest,
    ConversationReportResponse,
    ConversationSummary,
    DispatchPlanRequest,
)
from app.schemas.missions import ConversationDetailResponse, MissionSummary
from app.services.awa_service import AwaService

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(
    current_user: Annotated[User, Depends(require_permission("conversation:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[ConversationSummary]:
    """List persisted CEO <-> Awa conversations."""
    service = AwaService(session=session)
    return await service.list_conversations(owner=current_user)


@router.post("", response_model=ConversationDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("conversation:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ConversationDetailResponse:
    """Create a conversation with Awa and optionally analyze the initial CEO request."""
    service = AwaService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.create_conversation(
        payload=payload,
        owner=current_user,
        ip_address=client_ip,
    )


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation_detail(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("conversation:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ConversationDetailResponse:
    """Return full conversation history and missions created from it."""
    service = AwaService(session=session)
    return await service.get_conversation_detail(
        conversation_id=conversation_id, owner=current_user
    )


@router.post("/{conversation_id}/messages", response_model=ConversationDetailResponse)
async def send_message_to_awa(
    conversation_id: uuid.UUID,
    payload: ConversationMessageCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("conversation:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ConversationDetailResponse:
    """Send a CEO message to Awa and persist her structured coordination analysis."""
    service = AwaService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.send_message(
        conversation_id=conversation_id,
        payload=payload,
        owner=current_user,
        ip_address=client_ip,
    )


@router.post(
    "/{conversation_id}/dispatch-plan",
    response_model=list[MissionSummary],
    status_code=status.HTTP_201_CREATED,
)
async def dispatch_awa_plan(
    conversation_id: uuid.UUID,
    payload: DispatchPlanRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("mission:delegate"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[MissionSummary]:
    """Materialize Awa's structured proposal into persisted PostgreSQL missions & subtasks."""
    service = AwaService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.dispatch_plan(
        conversation_id=conversation_id,
        message_id=payload.message_id,
        owner=current_user,
        ip_address=client_ip,
    )


@router.get("/{conversation_id}/report", response_model=ConversationReportResponse)
async def get_conversation_report(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("conversation:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ConversationReportResponse:
    """Return Awa's factual consolidated report from persisted mission states."""
    service = AwaService(session=session)
    return await service.generate_conversation_report(
        conversation_id=conversation_id, owner=current_user
    )
