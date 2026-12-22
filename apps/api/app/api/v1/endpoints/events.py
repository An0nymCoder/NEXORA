from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.events.event_manager import (
    check_sse_slot_available,
    list_events_since,
    sse_event_stream,
)
from app.modules.events.outbox import OutboxService
from app.modules.identity.dependencies import AuthenticatedContext, get_current_context
from app.modules.identity.permissions import require_permission
from app.modules.phase5.access import accessible_organization_ids
from app.schemas.events import (
    EventListResponse,
    OutboxEntryRead,
    OutboxMetricsResponse,
    OutboxPendingResponse,
    OutboxRequeueResponse,
)

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=EventListResponse)
async def list_events(
    current_user: Annotated[User, Depends(require_permission("events:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    since_sequence_id: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> EventListResponse:
    """Fetch persisted events since sequence_id for client resynchronization."""
    allowed_org_ids = await accessible_organization_ids(session, current_user)
    items, last_seq = await list_events_since(
        session,
        since_sequence_id=since_sequence_id,
        limit=limit,
        organization_ids=allowed_org_ids,
    )
    return EventListResponse(items=items, last_sequence_id=last_seq)


@router.get("/stream")
async def stream_events(
    request: Request,
    current_user: Annotated[User, Depends(require_permission("events:stream"))],
    ctx: Annotated[AuthenticatedContext, Depends(get_current_context)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    last_event_id_header: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    last_event_id: Annotated[int | None, Query(ge=0)] = None,
) -> StreamingResponse:
    """Protected Server-Sent Events stream with Redis Pub/Sub and Last-Event-ID catch-up."""
    allowed_org_ids = await accessible_organization_ids(session, current_user)
    resume_id: int | None = last_event_id
    if resume_id is None and last_event_id_header is not None:
        try:
            parsed = int(last_event_id_header.strip())
            if parsed >= 0:
                resume_id = parsed
        except ValueError:
            resume_id = None

    await check_sse_slot_available(user_id=str(current_user.id))
    generator = sse_event_stream(
        request=request,
        settings=settings,
        last_event_id=resume_id,
        allowed_organization_ids=allowed_org_ids,
        user_id=str(current_user.id),
        jti=ctx.jti,
        acquire_slot=True,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/outbox/metrics", response_model=OutboxMetricsResponse)
async def get_outbox_metrics_endpoint(
    current_user: Annotated[User, Depends(require_permission("events:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OutboxMetricsResponse:
    """Return transactional outbox observability metrics scoped to the caller's organizations."""
    allowed_org_ids = await accessible_organization_ids(session, current_user)
    metrics = await OutboxService.get_observability_metrics(
        session,
        organization_ids=allowed_org_ids,
    )
    return OutboxMetricsResponse(**metrics)


@router.get("/outbox/pending", response_model=OutboxPendingResponse)
async def list_outbox_entries_endpoint(
    current_user: Annotated[User, Depends(require_permission("events:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: Annotated[str | None, Query(pattern="^(pending|published|failed)$")] = "pending",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> OutboxPendingResponse:
    """List transactional outbox entries scoped to the caller's organizations."""
    allowed_org_ids = await accessible_organization_ids(session, current_user)
    entries = await OutboxService.list_entries(
        session,
        organization_ids=allowed_org_ids,
        status_filter=status_filter,
        limit=limit,
    )
    return OutboxPendingResponse(items=[OutboxEntryRead.model_validate(e) for e in entries])


@router.post("/outbox/{outbox_id}/requeue", response_model=OutboxRequeueResponse)
async def requeue_outbox_entry_endpoint(
    outbox_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OutboxRequeueResponse:
    """Requeue a failed outbox entry for retry (CEO governance permission required)."""
    allowed_org_ids = await accessible_organization_ids(session, current_user)
    try:
        entry = await OutboxService.requeue_failed(
            session,
            outbox_id=outbox_id,
            organization_ids=allowed_org_ids,
            actor_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Outbox entry not found.",
        )
    await session.commit()
    return OutboxRequeueResponse(requeued=True, entry=OutboxEntryRead.model_validate(entry))
