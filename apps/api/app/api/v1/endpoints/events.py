from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.events.event_manager import (
    acquire_sse_slot,
    list_events_since,
    sse_event_stream,
)
from app.modules.identity.permissions import require_permission
from app.schemas.events import EventListResponse

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=EventListResponse)
async def list_events(
    _current_user: Annotated[User, Depends(require_permission("events:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    since_sequence_id: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> EventListResponse:
    """Fetch persisted events since sequence_id for client resynchronization."""
    items, last_seq = await list_events_since(
        session, since_sequence_id=since_sequence_id, limit=limit
    )
    return EventListResponse(items=items, last_sequence_id=last_seq)


@router.get("/stream")
async def stream_events(
    request: Request,
    _current_user: Annotated[User, Depends(require_permission("events:stream"))],
    settings: Annotated[Settings, Depends(get_settings)],
    last_event_id_header: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    last_event_id: Annotated[int | None, Query(ge=0)] = None,
) -> StreamingResponse:
    """Protected Server-Sent Events stream with Redis Pub/Sub and Last-Event-ID catch-up."""
    resume_id: int | None = last_event_id
    if resume_id is None and last_event_id_header is not None:
        try:
            parsed = int(last_event_id_header.strip())
            if parsed >= 0:
                resume_id = parsed
        except ValueError:
            resume_id = None

    await acquire_sse_slot()
    generator = sse_event_stream(
        request=request,
        settings=settings,
        last_event_id=resume_id,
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
