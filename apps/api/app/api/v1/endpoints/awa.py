from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.ai_gateway import LlmGatewayPort
from app.modules.identity.permissions import require_permission
from app.schemas.awa import (
    AwaAnalyzeRequest,
    AwaConversationCreateRequest,
    AwaConversationDetailResponse,
    AwaConversationMessageRequest,
    AwaConversationSummary,
    AwaDraftApproveResponse,
    AwaDraftDecisionRequest,
    AwaDraftListResponse,
    AwaDraftUpdateRequest,
    AwaLlmStatusResponse,
    AwaPlanDraftDetail,
)
from app.services.awa_planning_service import AwaPlanningService

router = APIRouter(prefix="/awa", tags=["awa"])


def get_awa_llm_gateway() -> LlmGatewayPort | None:
    """Dependency hook allowing controlled AI Gateway injection in tests."""
    return None


@router.get("/llm/status", response_model=AwaLlmStatusResponse)
async def get_awa_llm_status(
    _current_user: Annotated[User, Depends(require_permission("awa:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AwaLlmStatusResponse:
    """Inspect configured AI Gateway provider/model and safety flags without calling LLM."""
    service = AwaPlanningService(session=session, settings=settings)
    return await service.get_llm_status()


@router.get("/conversations", response_model=list[AwaConversationSummary])
async def list_awa_conversations(
    current_user: Annotated[User, Depends(require_permission("awa:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[AwaConversationSummary]:
    """List CEO conversational planning threads with Awa."""
    service = AwaPlanningService(session=session, settings=settings)
    return await service.list_awa_conversations(owner=current_user)


@router.post(
    "/conversations",
    response_model=AwaConversationDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_awa_conversation(
    payload: AwaConversationCreateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("awa:analyze"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    gateway: Annotated[LlmGatewayPort | None, Depends(get_awa_llm_gateway)],
) -> AwaConversationDetailResponse:
    """Create an isolated planning conversation with Awa (optional initial LLM reasoning turn)."""
    service = AwaPlanningService(session=session, settings=settings, llm_gateway=gateway)
    client_ip = request.client.host if request.client else None
    return await service.create_awa_conversation(
        payload=payload, owner=current_user, ip_address=client_ip
    )


@router.get("/conversations/{conversation_id}", response_model=AwaConversationDetailResponse)
async def get_awa_conversation(
    conversation_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("awa:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AwaConversationDetailResponse:
    """Resume an isolated Awa planning conversation with full message history and drafts."""
    service = AwaPlanningService(session=session, settings=settings)
    return await service.get_awa_conversation_detail(
        conversation_id=conversation_id, owner=current_user
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AwaConversationDetailResponse,
)
async def send_awa_conversation_message(
    conversation_id: uuid.UUID,
    payload: AwaConversationMessageRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("awa:analyze"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    gateway: Annotated[LlmGatewayPort | None, Depends(get_awa_llm_gateway)],
) -> AwaConversationDetailResponse:
    """Send a CEO message to Awa in an existing conversation, preserving context & memory."""
    service = AwaPlanningService(session=session, settings=settings, llm_gateway=gateway)
    client_ip = request.client.host if request.client else None
    return await service.send_awa_conversation_message(
        conversation_id=conversation_id,
        payload=payload,
        owner=current_user,
        ip_address=client_ip,
    )


@router.post(
    "/analyze",
    response_model=AwaPlanDraftDetail,
    status_code=status.HTTP_201_CREATED,
)
async def analyze_ceo_request(
    payload: AwaAnalyzeRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("awa:analyze"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AwaPlanDraftDetail:
    """Analyze a CEO request and persist a structured plan draft (zero execution)."""
    service = AwaPlanningService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.analyze_and_create_draft(
        payload=payload, actor=current_user, ip_address=client_ip
    )


@router.get("/drafts", response_model=AwaDraftListResponse)
async def list_awa_drafts(
    current_user: Annotated[User, Depends(require_permission("awa:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> AwaDraftListResponse:
    """List persisted Awa structured plan drafts."""
    service = AwaPlanningService(session=session, settings=settings)
    return await service.list_drafts(actor=current_user, status_filter=status_filter)


@router.get("/drafts/{draft_id}", response_model=AwaPlanDraftDetail)
async def get_awa_draft(
    draft_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("awa:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AwaPlanDraftDetail:
    """Fetch a single persisted Awa plan draft."""
    service = AwaPlanningService(session=session, settings=settings)
    return await service.get_draft(draft_id=draft_id, actor=current_user)


@router.patch("/drafts/{draft_id}", response_model=AwaPlanDraftDetail)
async def update_awa_draft(
    draft_id: uuid.UUID,
    payload: AwaDraftUpdateRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("awa:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AwaPlanDraftDetail:
    """CEO-only amendment of a draft with DAG, lead, skill integrity, and floor re-validation."""
    service = AwaPlanningService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.update_draft(
        draft_id=draft_id, payload=payload, actor=current_user, ip_address=client_ip
    )


@router.post("/drafts/{draft_id}/approve", response_model=AwaDraftApproveResponse)
async def approve_awa_draft(
    draft_id: uuid.UUID,
    payload: AwaDraftDecisionRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("awa:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AwaDraftApproveResponse:
    """CEO-only validation: materializes draft into persisted missions without auto-executing."""
    service = AwaPlanningService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.approve_draft(
        draft_id=draft_id, payload=payload, actor=current_user, ip_address=client_ip
    )


@router.post("/drafts/{draft_id}/reject", response_model=AwaPlanDraftDetail)
async def reject_awa_draft(
    draft_id: uuid.UUID,
    payload: AwaDraftDecisionRequest,
    request: Request,
    current_user: Annotated[User, Depends(require_permission("awa:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AwaPlanDraftDetail:
    """CEO-only refusal of an Awa mission plan draft."""
    service = AwaPlanningService(session=session, settings=settings)
    client_ip = request.client.host if request.client else None
    return await service.reject_draft(
        draft_id=draft_id, payload=payload, actor=current_user, ip_address=client_ip
    )
