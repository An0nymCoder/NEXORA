from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from fastapi import HTTPException, Request, status
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx, redact_sensitive
from app.database.models.event import EventRecord
from app.database.session import get_session_factory
from app.schemas.events import EventEnvelope, NexoraEventType

logger = logging.getLogger(__name__)

EVENTS_CHANNEL = "nexora:events"
MAX_SSE_CONNECTIONS = 20
HEARTBEAT_INTERVAL_SECONDS = 15.0

_active_sse_connections = 0
_sse_lock = asyncio.Lock()


async def acquire_sse_slot() -> None:
    global _active_sse_connections
    async with _sse_lock:
        if _active_sse_connections >= MAX_SSE_CONNECTIONS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Maximum concurrent SSE streams reached.",
            )
        _active_sse_connections += 1


async def release_sse_slot() -> None:
    global _active_sse_connections
    async with _sse_lock:
        _active_sse_connections = max(0, _active_sse_connections - 1)


def get_active_sse_count() -> int:
    return _active_sse_connections


async def persist_event(
    session: AsyncSession,
    *,
    event_type: NexoraEventType,
    aggregate_type: str,
    aggregate_id: str,
    actor_id: str | None = None,
    payload: dict[str, Any] | None = None,
    correlation_id: str | None = None,
) -> EventEnvelope:
    """Persist a validated, redacted domain event in PostgreSQL within the active transaction."""
    safe_payload = redact_sensitive(payload or {})
    record = EventRecord(
        type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        actor_id=actor_id,
        correlation_id=correlation_id or correlation_id_ctx.get(),
        payload=safe_payload,
    )
    session.add(record)
    await session.flush()
    await session.refresh(record)
    return EventEnvelope.model_validate(record)


async def publish_event_to_redis(envelope: EventEnvelope, settings: Settings) -> bool:
    """Publish a persisted EventEnvelope to Redis Pub/Sub without failing DB truth."""
    client = aioredis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
        socket_connect_timeout=2.0,
        socket_timeout=2.0,
    )
    try:
        await client.publish(EVENTS_CHANNEL, envelope.model_dump_json())
        return True
    except RedisError as exc:
        logger.warning(
            "Failed to publish event to Redis Pub/Sub",
            extra={
                "extra_data": {
                    "event_type": envelope.type,
                    "sequence_id": envelope.sequence_id,
                    "error": type(exc).__name__,
                }
            },
        )
        return False
    finally:
        await client.aclose()


async def list_events_since(
    session: AsyncSession,
    *,
    since_sequence_id: int = 0,
    limit: int = 100,
) -> tuple[list[EventEnvelope], int]:
    """Fetch persisted events after a sequence_id for SSE catch-up / REST resync."""
    stmt = (
        select(EventRecord)
        .where(EventRecord.sequence_id > since_sequence_id)
        .order_by(EventRecord.sequence_id.asc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    items = [EventEnvelope.model_validate(row) for row in rows]
    last_seq = items[-1].sequence_id if items else since_sequence_id
    return items, last_seq


def format_sse_frame(
    *,
    event_name: str,
    data: str,
    event_id: int | str | None = None,
    retry_ms: int | None = None,
) -> str:
    """Serialize an SSE frame according to the EventSource specification."""
    lines: list[str] = []
    if retry_ms is not None:
        lines.append(f"retry: {retry_ms}")
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event_name}")
    for line in data.splitlines() or [""]:
        lines.append(f"data: {line}")
    return "\n".join(lines) + "\n\n"


async def sse_event_stream(
    *,
    request: Request,
    settings: Settings,
    last_event_id: int | None = None,
) -> AsyncGenerator[str, None]:
    """Yield SSE frames: initial catch-up from PostgreSQL, then live Redis Pub/Sub + heartbeats."""
    last_sent_seq = last_event_id if last_event_id is not None and last_event_id >= 0 else 0
    redis_client = aioredis.from_url(
        settings.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
        socket_connect_timeout=2.0,
        socket_timeout=2.0,
    )
    pubsub = redis_client.pubsub()

    try:
        # Subscribe to Redis Pub/Sub before catch-up so zero events are missed in the gap
        try:
            await pubsub.subscribe(EVENTS_CHANNEL)
        except RedisError as exc:
            logger.error(
                "Redis subscribe failed for SSE",
                extra={"extra_data": {"error": type(exc).__name__}},
            )
            yield format_sse_frame(
                event_name="connected",
                data=json.dumps(
                    {"status": "connected", "timestamp": datetime.now(UTC).isoformat()}
                ),
                retry_ms=5000,
            )
            yield format_sse_frame(
                event_name="system.health_changed",
                data=json.dumps(
                    {"status": "degraded", "detail": "Redis event broker unreachable."}
                ),
            )
            return

        # Initial connection frame with bounded retry hint
        yield format_sse_frame(
            event_name="connected",
            data=json.dumps({"status": "connected", "timestamp": datetime.now(UTC).isoformat()}),
            retry_ms=5000,
        )

        # Replay missed events from PostgreSQL if Last-Event-ID was supplied
        if last_event_id is not None:
            factory = get_session_factory()
            async with factory() as session:
                missed, _ = await list_events_since(
                    session, since_sequence_id=last_event_id, limit=100
                )
            for item in missed:
                if await request.is_disconnected():
                    return
                last_sent_seq = max(last_sent_seq, item.sequence_id)
                yield format_sse_frame(
                    event_name=item.type,
                    event_id=item.sequence_id,
                    data=item.model_dump_json(),
                )

        last_heartbeat = asyncio.get_running_loop().time()
        while True:
            if await request.is_disconnected():
                break

            try:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            except RedisError as exc:
                logger.error(
                    "Redis Pub/Sub read error in SSE stream",
                    extra={"extra_data": {"error": type(exc).__name__}},
                )
                yield format_sse_frame(
                    event_name="system.health_changed",
                    data=json.dumps(
                        {"status": "degraded", "detail": "Realtime broker connection lost."}
                    ),
                )
                break

            if msg and msg.get("type") == "message":
                raw_data = str(msg.get("data", ""))
                try:
                    envelope = EventEnvelope.model_validate_json(raw_data)
                except ValueError:
                    continue
                if envelope.sequence_id > last_sent_seq:
                    last_sent_seq = envelope.sequence_id
                    yield format_sse_frame(
                        event_name=envelope.type,
                        event_id=envelope.sequence_id,
                        data=envelope.model_dump_json(),
                    )
                    last_heartbeat = asyncio.get_running_loop().time()
            else:
                now = asyncio.get_running_loop().time()
                if now - last_heartbeat >= HEARTBEAT_INTERVAL_SECONDS:
                    yield format_sse_frame(
                        event_name="heartbeat",
                        data=json.dumps({"timestamp": datetime.now(UTC).isoformat()}),
                    )
                    last_heartbeat = now
    finally:
        try:
            await pubsub.unsubscribe(EVENTS_CHANNEL)
        except Exception:
            pass
        try:
            await pubsub.aclose()
        except Exception:
            pass
        try:
            await redis_client.aclose()
        except Exception:
            pass
        await release_sse_slot()
