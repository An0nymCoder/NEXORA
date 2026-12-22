from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from fastapi import HTTPException, Request, status
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.logging import correlation_id_ctx, redact_sensitive
from app.database.models.event import EventOutbox, EventRecord
from app.database.session import get_redis_client, get_session_factory
from app.modules.events.outbox import (
    OutboxConsumerDeduplicator,
    OutboxService,
    get_outbox_metrics,
)
from app.schemas.events import EventEnvelope, NexoraEventType

logger = logging.getLogger(__name__)

EVENTS_CHANNEL = "nexora:events"
MAX_SSE_CONNECTIONS = 20
MAX_SSE_CONNECTIONS_PER_USER = 5
HEARTBEAT_INTERVAL_SECONDS = 15.0
CATCHUP_INTERVAL_SECONDS = 15.0
CATCHUP_OVERLAP_WINDOW = 50

_active_sse_connections = 0
_active_sse_by_user: dict[str, int] = {}
_sse_lock = asyncio.Lock()


async def check_sse_slot_available(user_id: str | None = None) -> None:
    """Best-effort non-mutating check so the HTTP endpoint can return 429 before streaming."""
    async with _sse_lock:
        if _active_sse_connections >= MAX_SSE_CONNECTIONS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Maximum concurrent SSE streams reached.",
            )
        if user_id and _active_sse_by_user.get(user_id, 0) >= MAX_SSE_CONNECTIONS_PER_USER:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Maximum concurrent SSE streams per user reached.",
            )


async def acquire_sse_slot(user_id: str | None = None) -> None:
    global _active_sse_connections
    async with _sse_lock:
        if _active_sse_connections >= MAX_SSE_CONNECTIONS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Maximum concurrent SSE streams reached.",
            )
        if user_id and _active_sse_by_user.get(user_id, 0) >= MAX_SSE_CONNECTIONS_PER_USER:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Maximum concurrent SSE streams per user reached.",
            )
        _active_sse_connections += 1
        if user_id:
            _active_sse_by_user[user_id] = _active_sse_by_user.get(user_id, 0) + 1


async def release_sse_slot(user_id: str | None = None) -> None:
    global _active_sse_connections
    async with _sse_lock:
        _active_sse_connections = max(0, _active_sse_connections - 1)
        if user_id and user_id in _active_sse_by_user:
            remaining = _active_sse_by_user[user_id] - 1
            if remaining <= 0:
                del _active_sse_by_user[user_id]
            else:
                _active_sse_by_user[user_id] = remaining


def get_active_sse_count() -> int:
    return _active_sse_connections


async def _lookup_org_column(session: AsyncSession, model: Any, column: Any, value: Any) -> Any:
    try:
        parsed = uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None
    return (await session.execute(select(column).where(model.id == parsed))).scalar_one_or_none()


async def _resolve_event_organization_id(
    session: AsyncSession,
    *,
    aggregate_type: str,
    aggregate_id: str,
    payload: dict[str, Any],
) -> uuid.UUID | None:
    raw_org = payload.get("organization_id")
    if raw_org:
        try:
            return uuid.UUID(str(raw_org))
        except (ValueError, TypeError):
            pass

    mission_ref = payload.get("mission_id")
    if mission_ref:
        from app.database.models.mission import Mission

        found = await _lookup_org_column(
            session, Mission, Mission.organization_id, mission_ref
        )
        if found is not None:
            return found

    if aggregate_type == "organization":
        try:
            return uuid.UUID(str(aggregate_id))
        except (ValueError, TypeError):
            return None
    if aggregate_type == "mission":
        from app.database.models.mission import Mission

        return await _lookup_org_column(
            session, Mission, Mission.organization_id, aggregate_id
        )
    if aggregate_type == "department":
        from app.database.models.department import Department

        return await _lookup_org_column(
            session, Department, Department.organization_id, aggregate_id
        )
    if aggregate_type == "agent":
        from app.database.models.agent import Agent

        return await _lookup_org_column(session, Agent, Agent.organization_id, aggregate_id)
    if aggregate_type == "conversation":
        from app.database.models.conversation import Conversation

        return await _lookup_org_column(
            session, Conversation, Conversation.organization_id, aggregate_id
        )
    if aggregate_type == "awa_plan_draft":
        from app.database.models.plan_draft import AwaPlanDraft

        return await _lookup_org_column(
            session, AwaPlanDraft, AwaPlanDraft.organization_id, aggregate_id
        )
    if aggregate_type == "skill":
        from app.database.models.skill import Skill

        return await _lookup_org_column(session, Skill, Skill.organization_id, aggregate_id)
    if aggregate_type == "runtime_session":
        from app.database.models.runtime_session import RuntimeSession

        return await _lookup_org_column(
            session, RuntimeSession, RuntimeSession.organization_id, aggregate_id
        )
    if aggregate_type == "audit_log":
        from app.database.models.audit_log import AuditLog

        return await _lookup_org_column(
            session, AuditLog, AuditLog.organization_id, aggregate_id
        )
    if aggregate_type == "orchestration":
        from app.database.models.collaboration import Orchestration

        return await _lookup_org_column(
            session, Orchestration, Orchestration.organization_id, aggregate_id
        )
    if aggregate_type == "orchestration_task":
        from app.database.models.collaboration import OrchestrationTask

        return await _lookup_org_column(
            session, OrchestrationTask, OrchestrationTask.organization_id, aggregate_id
        )
    if aggregate_type == "task_assignment":
        from app.database.models.collaboration import TaskAssignment

        return await _lookup_org_column(
            session, TaskAssignment, TaskAssignment.organization_id, aggregate_id
        )
    if aggregate_type == "agent_message":
        from app.database.models.collaboration import AgentMessage

        return await _lookup_org_column(
            session, AgentMessage, AgentMessage.organization_id, aggregate_id
        )
    if aggregate_type == "collaboration_request":
        from app.database.models.collaboration import CollaborationRequest

        return await _lookup_org_column(
            session, CollaborationRequest, CollaborationRequest.organization_id, aggregate_id
        )
    if aggregate_type == "workflow_instance":
        from app.database.models.collaboration import WorkflowInstance

        return await _lookup_org_column(
            session, WorkflowInstance, WorkflowInstance.organization_id, aggregate_id
        )
    if aggregate_type == "workflow_definition":
        from app.database.models.collaboration import WorkflowDefinition

        return await _lookup_org_column(
            session, WorkflowDefinition, WorkflowDefinition.organization_id, aggregate_id
        )
    if aggregate_type == "governance_request":
        from app.database.models.collaboration import GovernanceRequest

        return await _lookup_org_column(
            session, GovernanceRequest, GovernanceRequest.organization_id, aggregate_id
        )
    if aggregate_type == "skill_execution":
        from app.database.models.skill import SkillExecution

        return await _lookup_org_column(
            session, SkillExecution, SkillExecution.organization_id, aggregate_id
        )
    if aggregate_type == "mission_deliverable":
        from app.database.models.mission import MissionDeliverable

        return await _lookup_org_column(
            session, MissionDeliverable, MissionDeliverable.organization_id, aggregate_id
        )
    if aggregate_type == "resource_lock":
        from app.database.models.collaboration import ResourceLock

        return await _lookup_org_column(
            session, ResourceLock, ResourceLock.organization_id, aggregate_id
        )
    if aggregate_type in {"skill_registry", "user", "role"}:
        # `payload.get("organization_id")` was already checked at the top of this function.
        return None
    return None


async def persist_event(
    session: AsyncSession,
    *,
    event_type: NexoraEventType,
    aggregate_type: str,
    aggregate_id: str,
    actor_id: str | None = None,
    payload: dict[str, Any] | None = None,
    correlation_id: str | None = None,
    organization_id: uuid.UUID | None = None,
) -> EventEnvelope:
    """Persist a validated, redacted domain event in PostgreSQL within the active transaction."""
    safe_payload = redact_sensitive(payload or {})
    resolved_org_id = organization_id or await _resolve_event_organization_id(
        session,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload=safe_payload,
    )
    record = EventRecord(
        type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        organization_id=resolved_org_id,
        actor_id=actor_id,
        correlation_id=correlation_id or correlation_id_ctx.get(),
        payload=safe_payload,
    )
    session.add(record)
    await session.flush()
    await session.refresh(record)
    envelope = EventEnvelope.model_validate(record)

    max_attempts = 5
    try:
        max_attempts = get_settings().OUTBOX_MAX_ATTEMPTS
    except Exception:
        pass

    outbox_entry = EventOutbox(
        event_id=record.id,
        sequence_id=record.sequence_id,
        organization_id=record.organization_id,
        channel=EVENTS_CHANNEL,
        payload_json=envelope.model_dump(mode="json"),
        idempotency_key=f"event:{record.id}:seq:{record.sequence_id}",
        status="pending",
        max_attempts=max_attempts,
    )
    session.add(outbox_entry)
    await session.flush()
    return envelope


async def publish_event_to_redis(envelope: EventEnvelope, settings: Settings) -> bool:
    """Publish a persisted EventEnvelope to Redis Pub/Sub and mark outbox entry published."""
    try:
        client = get_redis_client(settings)
        await client.publish(EVENTS_CHANNEL, envelope.model_dump_json())
    except RedisError as exc:
        logger.warning(
            "Failed to publish event to Redis Pub/Sub (will retry via outbox)",
            extra={
                "extra_data": {
                    "event_type": envelope.type,
                    "sequence_id": envelope.sequence_id,
                    "error": type(exc).__name__,
                }
            },
        )
        return False

    try:
        factory = get_session_factory()
        async with factory() as session:
            marked = await OutboxService.mark_published_by_event_id(
                session, event_id=envelope.id
            )
            await session.commit()
            if marked:
                get_outbox_metrics().published_total += 1
    except Exception as exc:
        logger.debug(
            "Outbox fast-path mark_published skipped; worker will reconcile",
            extra={"extra_data": {"event_id": str(envelope.id), "error": type(exc).__name__}},
        )
    return True


async def list_events_since(
    session: AsyncSession,
    *,
    since_sequence_id: int = 0,
    limit: int = 100,
    organization_ids: set[uuid.UUID] | list[uuid.UUID] | None = None,
) -> tuple[list[EventEnvelope], int]:
    """Fetch persisted events after a sequence_id for SSE catch-up / REST resync."""
    stmt = (
        select(EventRecord)
        .where(EventRecord.sequence_id > since_sequence_id)
        .order_by(EventRecord.sequence_id.asc())
        .limit(limit)
    )
    if organization_ids is not None:
        allowed = list(organization_ids)
        if not allowed:
            return [], since_sequence_id
        stmt = stmt.where(EventRecord.organization_id.in_(allowed))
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
    allowed_organization_ids: set[uuid.UUID] | None = None,
    user_id: str | None = None,
    jti: str | None = None,
    acquire_slot: bool = True,
    revocation_check_interval_seconds: float = HEARTBEAT_INTERVAL_SECONDS,
    catchup_interval_seconds: float = CATCHUP_INTERVAL_SECONDS,
) -> AsyncGenerator[str, None]:
    """Yield SSE frames: initial catch-up from PostgreSQL, then live Redis Pub/Sub + heartbeats."""
    initial_floor = last_event_id if last_event_id is not None and last_event_id >= 0 else 0
    watermark_seq = initial_floor
    deduplicator = OutboxConsumerDeduplicator()
    redis_client: aioredis.Redis | None = None
    pubsub = None
    slot_acquired = False

    try:
        if acquire_slot:
            try:
                await acquire_sse_slot(user_id=user_id)
                slot_acquired = True
            except HTTPException:
                yield format_sse_frame(
                    event_name="system.health_changed",
                    data=json.dumps(
                        {
                            "status": "degraded",
                            "detail": "Maximum concurrent SSE streams reached.",
                        }
                    ),
                )
                return

        redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=2.0,
            socket_timeout=2.0,
        )
        pubsub = redis_client.pubsub()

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

        factory = get_session_factory()
        # Replay missed events from PostgreSQL in pages if Last-Event-ID was supplied
        if last_event_id is not None:
            cursor = last_event_id
            replayed = 0
            page_size = 100
            max_catchup_events = 2000
            while replayed < max_catchup_events:
                async with factory() as session:
                    missed, page_last_seq = await list_events_since(
                        session,
                        since_sequence_id=cursor,
                        limit=page_size,
                        organization_ids=allowed_organization_ids,
                    )
                if not missed:
                    break
                for item in missed:
                    if await request.is_disconnected():
                        return
                    if deduplicator.seen_or_record(event_id=item.id, sequence_id=item.sequence_id):
                        continue
                    watermark_seq = max(watermark_seq, item.sequence_id)
                    replayed += 1
                    yield format_sse_frame(
                        event_name=item.type,
                        event_id=item.sequence_id,
                        data=item.model_dump_json(),
                    )
                if page_last_seq <= cursor or len(missed) < page_size:
                    break
                cursor = page_last_seq
        else:
            async with factory() as session:
                current_tip = (
                    await session.execute(select(func.max(EventRecord.sequence_id)))
                ).scalar_one()
                initial_floor = int(current_tip or 0)
                watermark_seq = initial_floor

        now_mono = asyncio.get_running_loop().time()
        last_heartbeat = now_mono
        last_revocation_check = now_mono
        last_catchup_check = now_mono

        while True:
            if await request.is_disconnected():
                break

            now_mono = asyncio.get_running_loop().time()
            if jti and (now_mono - last_revocation_check) >= revocation_check_interval_seconds:
                last_revocation_check = now_mono
                try:
                    is_revoked = await get_redis_client(settings).exists(f"revoked_jti:{jti}")
                except RedisError as exc:
                    logger.warning(
                        "Redis revocation check failed during SSE stream",
                        extra={"extra_data": {"error": type(exc).__name__}},
                    )
                    yield format_sse_frame(
                        event_name="system.health_changed",
                        data=json.dumps(
                            {"status": "degraded", "detail": "Session revocation check failed."}
                        ),
                    )
                    break
                if is_revoked:
                    yield format_sse_frame(
                        event_name="session_revoked",
                        data=json.dumps({"detail": "Session has been revoked."}),
                    )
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
                if (
                    allowed_organization_ids is not None
                    and envelope.organization_id not in allowed_organization_ids
                ):
                    continue
                if last_event_id is not None and envelope.sequence_id <= last_event_id:
                    continue
                # Deduplicate by (event_id, sequence_id) instead of dropping out-of-order seqs.
                if not deduplicator.seen_or_record(
                    event_id=envelope.id, sequence_id=envelope.sequence_id
                ):
                    watermark_seq = max(watermark_seq, envelope.sequence_id)
                    yield format_sse_frame(
                        event_name=envelope.type,
                        event_id=envelope.sequence_id,
                        data=envelope.model_dump_json(),
                    )
                    last_heartbeat = asyncio.get_running_loop().time()
            else:
                now = asyncio.get_running_loop().time()
                if (now - last_catchup_check) >= catchup_interval_seconds:
                    last_catchup_check = now
                    catchup_since = max(initial_floor, watermark_seq - CATCHUP_OVERLAP_WINDOW)
                    try:
                        async with factory() as session:
                            missed, _ = await list_events_since(
                                session,
                                since_sequence_id=catchup_since,
                                limit=200,
                                organization_ids=allowed_organization_ids,
                            )
                        for item in missed:
                            if await request.is_disconnected():
                                return
                            if deduplicator.seen_or_record(
                                event_id=item.id, sequence_id=item.sequence_id
                            ):
                                continue
                            watermark_seq = max(watermark_seq, item.sequence_id)
                            yield format_sse_frame(
                                event_name=item.type,
                                event_id=item.sequence_id,
                                data=item.model_dump_json(),
                            )
                            last_heartbeat = asyncio.get_running_loop().time()
                    except Exception as exc:
                        logger.warning(
                            "Periodic SSE DB catch-up failed",
                            extra={"extra_data": {"error": type(exc).__name__}},
                        )
                if now - last_heartbeat >= HEARTBEAT_INTERVAL_SECONDS:
                    yield format_sse_frame(
                        event_name="heartbeat",
                        data=json.dumps({"timestamp": datetime.now(UTC).isoformat()}),
                    )
                    last_heartbeat = now
    finally:
        if pubsub is not None:
            try:
                await pubsub.unsubscribe(EVENTS_CHANNEL)
            except Exception:
                pass
            try:
                await pubsub.aclose()
            except Exception:
                pass
        if redis_client is not None:
            try:
                await redis_client.aclose()
            except Exception:
                pass
        if slot_acquired:
            await release_sse_slot(user_id=user_id)
