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
    AgentMessageItem,
    ConversationListResponse,
    MessageCreateRequest,
    MessageListResponse,
    MessageReadResponse,
)
from app.services.communication_service import CommunicationService

router = APIRouter(prefix="/messages", tags=["communications"])


@router.get("", response_model=MessageListResponse)
async def list_messages(
    current_user: Annotated[User, Depends(require_permission("communication:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    mission_id: Annotated[uuid.UUID | None, Query()] = None,
    message_type: Annotated[str | None, Query()] = None,
    thread_key: Annotated[str | None, Query()] = None,
    sender_agent_id: Annotated[uuid.UUID | None, Query()] = None,
    recipient_agent_id: Annotated[uuid.UUID | None, Query()] = None,
    unread_only: Annotated[bool, Query()] = False,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> MessageListResponse:
    """List persisted inter-agent messages with pagination and filters."""
    service = CommunicationService(session=session)
    return await service.list_messages(
        actor=current_user,
        mission_id=mission_id,
        message_type=message_type,
        thread_key=thread_key,
        sender_agent_id=sender_agent_id,
        recipient_agent_id=recipient_agent_id,
        unread_only=unread_only,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=AgentMessageItem, status_code=status.HTTP_201_CREATED)
async def send_message(
    payload: MessageCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("communication:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AgentMessageItem:
    """Persist a structured message (informational only, never a privileged instruction)."""
    service = CommunicationService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.send_message(
        payload=payload, actor=current_user, ip_address=client_ip
    )


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    current_user: Annotated[User, Depends(require_permission("communication:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ConversationListResponse:
    """List mission and direct message threads with real unread counters."""
    service = CommunicationService(session=session)
    return await service.list_conversations(
        actor=current_user, page=page, page_size=page_size
    )


@router.post("/{message_id}/read", response_model=MessageReadResponse)
async def mark_message_read(
    message_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("communication:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> MessageReadResponse:
    """Mark a message as read (idempotent) and return its updated state."""
    service = CommunicationService(session=session)
    return await service.mark_read(message_id=message_id, actor=current_user)


@router.post("/{message_id}/archive", response_model=AgentMessageItem)
async def archive_message(
    message_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("communication:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AgentMessageItem:
    """Archive a message (idempotent, org- and participant-checked)."""
    service = CommunicationService(session=session)
    return await service.archive_message(message_id=message_id, actor=current_user)
