from __future__ import annotations

import json
import logging
import time
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.logging import correlation_id_ctx, redact_text
from app.database.models.event import EventOutbox, EventRecord
from app.database.session import get_redis_client
from app.repositories.audit_repository import AuditRepository

logger = logging.getLogger(__name__)

PublisherFn = Callable[[str, str], Awaitable[None]]


@dataclass(slots=True)
class OutboxBatchResult:
    claimed: int = 0
    published: int = 0
    retried: int = 0
    failed: int = 0
    duration_ms: int = 0


class OutboxMetricsRegistry:
    """In-process counters for transactional outbox observability."""

    def __init__(self) -> None:
        self.published_total: int = 0
        self.retried_total: int = 0
        self.failed_total: int = 0
        self.deduplicated_total: int = 0
        self.last_batch_at: datetime | None = None

    def snapshot(self) -> dict[str, Any]:
        return {
            "published_total": self.published_total,
            "retried_total": self.retried_total,
            "failed_total": self.failed_total,
            "deduplicated_total": self.deduplicated_total,
            "last_batch_at": self.last_batch_at.isoformat() if self.last_batch_at else None,
        }


_outbox_metrics = OutboxMetricsRegistry()


def get_outbox_metrics() -> OutboxMetricsRegistry:
    return _outbox_metrics


class OutboxConsumerDeduplicator:
    """Bounded LRU deduplicator for event consumers (SSE / workers) keyed by event_id & sequence."""

    def __init__(self, max_entries: int = 4096) -> None:
        self._max_entries = max(64, max_entries)
        self._seen: OrderedDict[str, int] = OrderedDict()

    def seen_or_record(self, *, event_id: uuid.UUID | str, sequence_id: int) -> bool:
        """Return True if already seen (duplicate), otherwise record and return False."""
        key = f"{event_id}:{sequence_id}"
        if key in self._seen:
            self._seen.move_to_end(key)
            _outbox_metrics.deduplicated_total += 1
            return True
        self._seen[key] = sequence_id
        while len(self._seen) > self._max_entries:
            self._seen.popitem(last=False)
        return False


def compute_backoff_seconds(
    *,
    attempts: int,
    base_seconds: float,
    max_seconds: float,
) -> float:
    exponent = max(0, attempts - 1)
    return min(max_seconds, base_seconds * (2**exponent))


async def _default_redis_publisher(settings: Settings, channel: str, payload: str) -> None:
    client = get_redis_client(settings)
    await client.publish(channel, payload)


@dataclass(slots=True)
class _ClaimedOutboxEntry:
    id: uuid.UUID
    sequence_id: int
    channel: str
    payload_json: dict[str, Any]
    attempts: int
    max_attempts: int


class OutboxService:
    """Transactional Outbox processor using FOR UPDATE SKIP LOCKED and exponential backoff."""

    @staticmethod
    async def mark_published_by_event_id(
        session: AsyncSession,
        *,
        event_id: uuid.UUID,
        now: datetime | None = None,
    ) -> bool:
        ts = now or datetime.now(UTC)
        res = await session.execute(
            update(EventOutbox)
            .where(EventOutbox.event_id == event_id, EventOutbox.status != "published")
            .values(status="published", published_at=ts, last_error=None, updated_at=ts)
        )
        return bool(res.rowcount and res.rowcount > 0)

    @staticmethod
    async def process_batch_two_phase(
        session_factory: async_sessionmaker[AsyncSession],
        *,
        settings: Settings,
        batch_size: int | None = None,
        publisher_fn: PublisherFn | None = None,
        now: datetime | None = None,
        lease_seconds: int = 60,
    ) -> OutboxBatchResult:
        """Claim with short lease in TX1, publish outside any DB TX, finalize in TX2."""
        started = time.monotonic()
        current_time = now or datetime.now(UTC)
        limit = batch_size or settings.OUTBOX_BATCH_SIZE
        lease_until = current_time + timedelta(seconds=max(5, lease_seconds))

        async with session_factory() as claim_session:
            stmt = (
                select(EventOutbox)
                .where(
                    EventOutbox.status == "pending",
                    EventOutbox.next_attempt_at <= current_time,
                )
                .order_by(EventOutbox.sequence_id.asc())
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            rows = list((await claim_session.execute(stmt)).scalars().all())
            claimed: list[_ClaimedOutboxEntry] = []
            for entry in rows:
                claimed.append(
                    _ClaimedOutboxEntry(
                        id=entry.id,
                        sequence_id=entry.sequence_id,
                        channel=entry.channel,
                        payload_json=entry.payload_json,
                        attempts=entry.attempts,
                        max_attempts=entry.max_attempts,
                    )
                )
                entry.next_attempt_at = lease_until
            await claim_session.commit()

        result = OutboxBatchResult(claimed=len(claimed))
        if not claimed:
            _outbox_metrics.last_batch_at = current_time
            result.duration_ms = int((time.monotonic() - started) * 1000)
            return result

        async def _publish(channel: str, message: str) -> None:
            if publisher_fn is not None:
                await publisher_fn(channel, message)
            else:
                await _default_redis_publisher(settings, channel, message)

        outcomes: list[tuple[_ClaimedOutboxEntry, dict[str, Any]]] = []
        for item in claimed:
            try:
                payload_str = json.dumps(item.payload_json, separators=(",", ":"))
            except (TypeError, ValueError) as exc:
                new_attempts = item.attempts + 1
                err_msg = f"{type(exc).__name__}: {redact_text(str(exc))[:500]}"
                outcomes.append(
                    (
                        item,
                        {
                            "status": "failed",
                            "attempts": new_attempts,
                            "failed_at": current_time,
                            "last_error": err_msg,
                            "updated_at": current_time,
                        },
                    )
                )
                result.failed += 1
                _outbox_metrics.failed_total += 1
                logger.error(
                    "Outbox payload serialization failed",
                    extra={
                        "extra_data": {
                            "outbox_id": str(item.id),
                            "sequence_id": item.sequence_id,
                            "error": type(exc).__name__,
                        }
                    },
                )
                continue

            try:
                await _publish(item.channel, payload_str)
            except (RedisError, OSError, RuntimeError, ConnectionError) as exc:
                new_attempts = item.attempts + 1
                err_msg = f"{type(exc).__name__}: {redact_text(str(exc))[:500]}"
                if new_attempts >= item.max_attempts:
                    outcomes.append(
                        (
                            item,
                            {
                                "status": "failed",
                                "attempts": new_attempts,
                                "failed_at": current_time,
                                "last_error": err_msg,
                                "updated_at": current_time,
                            },
                        )
                    )
                    result.failed += 1
                    _outbox_metrics.failed_total += 1
                    new_status = "failed"
                else:
                    delay = compute_backoff_seconds(
                        attempts=new_attempts,
                        base_seconds=settings.OUTBOX_BASE_BACKOFF_SECONDS,
                        max_seconds=settings.OUTBOX_MAX_BACKOFF_SECONDS,
                    )
                    outcomes.append(
                        (
                            item,
                            {
                                "status": "pending",
                                "attempts": new_attempts,
                                "next_attempt_at": current_time + timedelta(seconds=delay),
                                "last_error": err_msg,
                                "updated_at": current_time,
                            },
                        )
                    )
                    result.retried += 1
                    _outbox_metrics.retried_total += 1
                    new_status = "pending"
                logger.warning(
                    "Outbox publish failed",
                    extra={
                        "extra_data": {
                            "outbox_id": str(item.id),
                            "sequence_id": item.sequence_id,
                            "attempts": new_attempts,
                            "status": new_status,
                            "error": type(exc).__name__,
                        }
                    },
                )
            else:
                outcomes.append(
                    (
                        item,
                        {
                            "status": "published",
                            "published_at": current_time,
                            "last_error": None,
                            "updated_at": current_time,
                        },
                    )
                )
                result.published += 1
                _outbox_metrics.published_total += 1

        async with session_factory() as finalize_session:
            for item, values in outcomes:
                await finalize_session.execute(
                    update(EventOutbox)
                    .where(EventOutbox.id == item.id, EventOutbox.status == "pending")
                    .values(**values)
                )
            await finalize_session.commit()

        _outbox_metrics.last_batch_at = current_time
        result.duration_ms = int((time.monotonic() - started) * 1000)
        return result

    @staticmethod
    async def process_batch(
        session: AsyncSession,
        *,
        settings: Settings,
        batch_size: int | None = None,
        publisher_fn: PublisherFn | None = None,
        now: datetime | None = None,
        commit_before_publish: bool = False,
        lease_seconds: int = 60,
    ) -> OutboxBatchResult:
        started = time.monotonic()
        current_time = now or datetime.now(UTC)
        limit = batch_size or settings.OUTBOX_BATCH_SIZE

        stmt = (
            select(EventOutbox)
            .where(
                EventOutbox.status == "pending",
                EventOutbox.next_attempt_at <= current_time,
            )
            .order_by(EventOutbox.sequence_id.asc())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        entries = list((await session.execute(stmt)).scalars().all())
        result = OutboxBatchResult(claimed=len(entries))
        if not entries:
            _outbox_metrics.last_batch_at = current_time
            result.duration_ms = int((time.monotonic() - started) * 1000)
            return result

        claimed_items: list[_ClaimedOutboxEntry] = [
            _ClaimedOutboxEntry(
                id=entry.id,
                sequence_id=entry.sequence_id,
                channel=entry.channel,
                payload_json=entry.payload_json,
                attempts=entry.attempts,
                max_attempts=entry.max_attempts,
            )
            for entry in entries
        ]
        if commit_before_publish:
            lease_until = current_time + timedelta(seconds=max(5, lease_seconds))
            for entry in entries:
                entry.next_attempt_at = lease_until
            await session.commit()

        async def _publish(channel: str, message: str) -> None:
            if publisher_fn is not None:
                await publisher_fn(channel, message)
            else:
                await _default_redis_publisher(settings, channel, message)

        entries_by_id = {entry.id: entry for entry in entries}
        for item in claimed_items:
            entry = entries_by_id[item.id]
            try:
                payload_str = json.dumps(item.payload_json, separators=(",", ":"))
            except (TypeError, ValueError) as exc:
                new_attempts = item.attempts + 1
                err_msg = f"{type(exc).__name__}: {redact_text(str(exc))[:500]}"
                if commit_before_publish:
                    await session.execute(
                        update(EventOutbox)
                        .where(EventOutbox.id == item.id, EventOutbox.status == "pending")
                        .values(
                            status="failed",
                            attempts=new_attempts,
                            failed_at=current_time,
                            last_error=err_msg,
                            updated_at=current_time,
                        )
                    )
                else:
                    entry.attempts = new_attempts
                    entry.status = "failed"
                    entry.failed_at = current_time
                    entry.last_error = err_msg
                result.failed += 1
                _outbox_metrics.failed_total += 1
                logger.error(
                    "Outbox payload serialization failed",
                    extra={
                        "extra_data": {
                            "outbox_id": str(item.id),
                            "sequence_id": item.sequence_id,
                            "error": type(exc).__name__,
                        }
                    },
                )
                continue

            try:
                await _publish(item.channel, payload_str)
            except (RedisError, OSError, RuntimeError, ConnectionError) as exc:
                new_attempts = item.attempts + 1
                err_msg = f"{type(exc).__name__}: {redact_text(str(exc))[:500]}"
                if new_attempts >= item.max_attempts:
                    new_status = "failed"
                    values = {
                        "status": "failed",
                        "attempts": new_attempts,
                        "failed_at": current_time,
                        "last_error": err_msg,
                        "updated_at": current_time,
                    }
                    result.failed += 1
                    _outbox_metrics.failed_total += 1
                else:
                    delay = compute_backoff_seconds(
                        attempts=new_attempts,
                        base_seconds=settings.OUTBOX_BASE_BACKOFF_SECONDS,
                        max_seconds=settings.OUTBOX_MAX_BACKOFF_SECONDS,
                    )
                    new_status = "pending"
                    values = {
                        "status": "pending",
                        "attempts": new_attempts,
                        "next_attempt_at": current_time + timedelta(seconds=delay),
                        "last_error": err_msg,
                        "updated_at": current_time,
                    }
                    result.retried += 1
                    _outbox_metrics.retried_total += 1

                if commit_before_publish:
                    await session.execute(
                        update(EventOutbox)
                        .where(EventOutbox.id == item.id, EventOutbox.status == "pending")
                        .values(**values)
                    )
                else:
                    entry.attempts = new_attempts
                    entry.status = new_status
                    entry.last_error = err_msg
                    if new_status == "failed":
                        entry.failed_at = current_time
                    else:
                        entry.next_attempt_at = values["next_attempt_at"]
                logger.warning(
                    "Outbox publish failed",
                    extra={
                        "extra_data": {
                            "outbox_id": str(item.id),
                            "sequence_id": item.sequence_id,
                            "attempts": new_attempts,
                            "status": new_status,
                            "error": type(exc).__name__,
                        }
                    },
                )
            else:
                if commit_before_publish:
                    await session.execute(
                        update(EventOutbox)
                        .where(EventOutbox.id == item.id, EventOutbox.status == "pending")
                        .values(
                            status="published",
                            published_at=current_time,
                            last_error=None,
                            updated_at=current_time,
                        )
                    )
                else:
                    entry.status = "published"
                    entry.published_at = current_time
                    entry.last_error = None
                result.published += 1
                _outbox_metrics.published_total += 1

        await session.flush()
        _outbox_metrics.last_batch_at = current_time
        result.duration_ms = int((time.monotonic() - started) * 1000)
        return result

    @staticmethod
    async def list_entries(
        session: AsyncSession,
        *,
        organization_ids: set[uuid.UUID] | list[uuid.UUID] | None = None,
        status_filter: str | None = None,
        limit: int = 50,
    ) -> list[EventOutbox]:
        stmt = select(EventOutbox).order_by(EventOutbox.sequence_id.desc()).limit(limit)
        if status_filter:
            stmt = stmt.where(EventOutbox.status == status_filter)
        if organization_ids is not None:
            allowed = list(organization_ids)
            if not allowed:
                return []
            stmt = stmt.where(EventOutbox.organization_id.in_(allowed))
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    async def requeue_failed(
        session: AsyncSession,
        *,
        outbox_id: uuid.UUID,
        organization_ids: set[uuid.UUID] | list[uuid.UUID] | None = None,
        actor_user_id: uuid.UUID | None = None,
        now: datetime | None = None,
    ) -> EventOutbox | None:
        stmt = select(EventOutbox).where(EventOutbox.id == outbox_id).with_for_update()
        if organization_ids is not None:
            allowed = list(organization_ids)
            if not allowed:
                return None
            stmt = stmt.where(EventOutbox.organization_id.in_(allowed))
        entry = (await session.execute(stmt)).scalar_one_or_none()
        if entry is None:
            return None
        if entry.status != "failed":
            raise ValueError(
                f"Only failed outbox entries can be requeued (current status: '{entry.status}')."
            )
        previous_attempts = entry.attempts
        current_time = now or datetime.now(UTC)
        entry.status = "pending"
        entry.attempts = 0
        entry.published_at = None
        entry.failed_at = None
        entry.last_error = None
        entry.next_attempt_at = current_time
        await session.flush()

        audit = AuditRepository(session)
        await audit.record(
            actor_user_id=actor_user_id,
            organization_id=entry.organization_id,
            actor_type="user" if actor_user_id else "system",
            action="outbox.entry.requeued",
            target_type="event_outbox",
            target_id=str(entry.id),
            status="success",
            correlation_id=correlation_id_ctx.get(),
            details={
                "event_id": str(entry.event_id),
                "sequence_id": entry.sequence_id,
                "previous_attempts": previous_attempts,
            },
        )
        return entry

    @staticmethod
    async def get_observability_metrics(
        session: AsyncSession,
        *,
        organization_ids: set[uuid.UUID] | list[uuid.UUID] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current_time = now or datetime.now(UTC)
        base_filter = []
        if organization_ids is not None:
            allowed = list(organization_ids)
            if not allowed:
                return {
                    "pending_count": 0,
                    "published_count": 0,
                    "failed_count": 0,
                    "oldest_pending_age_seconds": 0.0,
                    "counters": _outbox_metrics.snapshot(),
                }
            base_filter.append(EventOutbox.organization_id.in_(allowed))

        counts_stmt = (
            select(EventOutbox.status, func.count(EventOutbox.id))
            .where(*base_filter)
            .group_by(EventOutbox.status)
        )
        rows = (await session.execute(counts_stmt)).all()
        counts = {str(status_val): int(cnt) for status_val, cnt in rows}

        oldest_stmt = select(func.min(EventOutbox.created_at)).where(
            EventOutbox.status == "pending",
            *base_filter,
        )
        oldest_pending = (await session.execute(oldest_stmt)).scalar_one_or_none()
        oldest_age = (
            max(0.0, (current_time - oldest_pending).total_seconds())
            if oldest_pending is not None
            else 0.0
        )

        return {
            "pending_count": counts.get("pending", 0),
            "published_count": counts.get("published", 0),
            "failed_count": counts.get("failed", 0),
            "oldest_pending_age_seconds": round(oldest_age, 3),
            "counters": _outbox_metrics.snapshot(),
        }

    @staticmethod
    async def backfill_historical_events_organization(
        session: AsyncSession,
        *,
        batch_size: int = 500,
    ) -> int:
        """Idempotently backfill NULL organization_id on historical events."""
        from app.modules.events.event_manager import _resolve_event_organization_id

        stmt = (
            select(EventRecord)
            .where(EventRecord.organization_id.is_(None))
            .order_by(EventRecord.sequence_id.asc())
            .limit(batch_size)
        )
        rows = list((await session.execute(stmt)).scalars().all())
        updated = 0
        for record in rows:
            resolved = await _resolve_event_organization_id(
                session,
                aggregate_type=record.aggregate_type,
                aggregate_id=record.aggregate_id,
                payload=record.payload or {},
            )
            if resolved is not None:
                record.organization_id = resolved
                await session.execute(
                    update(EventOutbox)
                    .where(EventOutbox.event_id == record.id, EventOutbox.organization_id.is_(None))
                    .values(organization_id=resolved)
                )
                updated += 1
        if updated:
            await session.flush()
        return updated

    @staticmethod
    async def detect_stuck_entries(
        session: AsyncSession,
        *,
        organization_ids: set[uuid.UUID] | list[uuid.UUID] | None = None,
        stale_after_seconds: int = 300,
        now: datetime | None = None,
    ) -> list[EventOutbox]:
        """Return pending outbox entries older than stale_after_seconds for alerting."""
        current_time = now or datetime.now(UTC)
        cutoff = current_time - timedelta(seconds=max(1, stale_after_seconds))
        stmt = (
            select(EventOutbox)
            .where(EventOutbox.status == "pending", EventOutbox.created_at <= cutoff)
            .order_by(EventOutbox.sequence_id.asc())
        )
        if organization_ids is not None:
            allowed = list(organization_ids)
            if not allowed:
                return []
            stmt = stmt.where(EventOutbox.organization_id.in_(allowed))
        return list((await session.execute(stmt)).scalars().all())
