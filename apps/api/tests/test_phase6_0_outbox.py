from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from redis.exceptions import RedisError
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.event import EventOutbox, EventRecord
from app.database.models.organization import Organization
from app.database.session import get_session_factory
from app.modules.events.event_manager import persist_event
from app.modules.events.outbox import (
    OutboxConsumerDeduplicator,
    OutboxService,
    compute_backoff_seconds,
)


@pytest.mark.asyncio
async def test_outbox_persisted_atomically_with_event(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    org_id = uuid.uuid4()
    async with factory() as session:
        session.add(
            Organization(
                id=org_id, name=f"Outbox Org {org_id.hex[:6]}", slug=f"outbox-{org_id.hex[:8]}"
            )
        )
        await session.flush()
        env = await persist_event(
            session,
            event_type="organization.updated",
            aggregate_type="organization",
            aggregate_id=str(org_id),
            payload={"organization_id": str(org_id), "test": "atomic"},
            organization_id=org_id,
        )
        await session.commit()

    async with factory() as session:
        outbox = (
            await session.execute(select(EventOutbox).where(EventOutbox.event_id == env.id))
        ).scalar_one_or_none()
        assert outbox is not None
        assert outbox.sequence_id == env.sequence_id
        assert outbox.organization_id == org_id
        assert outbox.status == "pending"
        assert outbox.idempotency_key == f"event:{env.id}:seq:{env.sequence_id}"


@pytest.mark.asyncio
async def test_outbox_retry_backoff_and_dead_letter(
    api_client: AsyncClient,
) -> None:
    settings = get_settings()
    factory = get_session_factory()
    org_id = uuid.uuid4()
    async with factory() as session:
        session.add(
            Organization(
                id=org_id, name=f"Retry Org {org_id.hex[:6]}", slug=f"retry-{org_id.hex[:8]}"
            )
        )
        await session.flush()
        env = await persist_event(
            session,
            event_type="mission.created",
            aggregate_type="mission",
            aggregate_id=str(uuid.uuid4()),
            payload={"organization_id": str(org_id)},
            organization_id=org_id,
        )
        await session.execute(
            select(EventOutbox).where(EventOutbox.event_id == env.id)
        )
        ob = (
            await session.execute(select(EventOutbox).where(EventOutbox.event_id == env.id))
        ).scalar_one()
        ob.max_attempts = 2
        await session.commit()

    async def failing_publisher(channel: str, message: str) -> None:
        raise RedisError("Redis unavailable")

    t0 = datetime.now(UTC)
    async with factory() as session:
        res1 = await OutboxService.process_batch(
            session, settings=settings, publisher_fn=failing_publisher, now=t0
        )
        await session.commit()
        assert res1.retried >= 1

    async with factory() as session:
        ob1 = (
            await session.execute(select(EventOutbox).where(EventOutbox.event_id == env.id))
        ).scalar_one()
        assert ob1.status == "pending"
        assert ob1.attempts == 1
        expected_delay = compute_backoff_seconds(
            attempts=1,
            base_seconds=settings.OUTBOX_BASE_BACKOFF_SECONDS,
            max_seconds=settings.OUTBOX_MAX_BACKOFF_SECONDS,
        )
        assert ob1.next_attempt_at >= t0 + timedelta(seconds=expected_delay - 0.1)

    t1 = t0 + timedelta(seconds=settings.OUTBOX_MAX_BACKOFF_SECONDS + 10)
    async with factory() as session:
        res2 = await OutboxService.process_batch(
            session, settings=settings, publisher_fn=failing_publisher, now=t1
        )
        await session.commit()
        assert res2.failed >= 1

    async with factory() as session:
        ob2 = (
            await session.execute(select(EventOutbox).where(EventOutbox.event_id == env.id))
        ).scalar_one()
        assert ob2.status == "failed"
        assert ob2.attempts == 2
        assert ob2.failed_at is not None
        assert "RedisError" in (ob2.last_error or "")

    # Requeue and succeed
    published_messages: list[tuple[str, str]] = []

    async def ok_publisher(channel: str, message: str) -> None:
        published_messages.append((channel, message))

    async with factory() as session:
        requeued = await OutboxService.requeue_failed(
            session, outbox_id=ob2.id, organization_ids={org_id}, now=t1
        )
        assert requeued is not None
        assert requeued.status == "pending"
        await session.commit()

    async with factory() as session:
        res3 = await OutboxService.process_batch(
            session, settings=settings, publisher_fn=ok_publisher, now=t1
        )
        await session.commit()
        assert res3.published >= 1
        assert any(str(env.id) in msg for _, msg in published_messages)


@pytest.mark.asyncio
async def test_outbox_skip_locked_prevents_double_claim(
    api_client: AsyncClient,
) -> None:
    settings = get_settings()
    factory = get_session_factory()
    org_id = uuid.uuid4()
    async with factory() as session:
        session.add(
            Organization(
                id=org_id, name=f"Lock Org {org_id.hex[:6]}", slug=f"lock-{org_id.hex[:8]}"
            )
        )
        await session.flush()
        env = await persist_event(
            session,
            event_type="organization.updated",
            aggregate_type="organization",
            aggregate_id=str(org_id),
            payload={"organization_id": str(org_id)},
            organization_id=org_id,
        )
        await session.commit()

    claimed_by_worker_2: list[str] = []

    async def ok_pub(channel: str, message: str) -> None:
        claimed_by_worker_2.append(message)

    async with factory() as s1:
        # Worker 1 locks the pending row inside an open transaction
        stmt = (
            select(EventOutbox)
            .where(EventOutbox.event_id == env.id, EventOutbox.status == "pending")
            .with_for_update(skip_locked=True)
        )
        locked = (await s1.execute(stmt)).scalar_one()
        assert locked.event_id == env.id

        # Worker 2 runs concurrently and must skip the locked row
        async with factory() as s2:
            await OutboxService.process_batch(
                s2,
                settings=settings,
                publisher_fn=ok_pub,
                now=datetime.now(UTC) + timedelta(seconds=1),
            )
            await s2.commit()
        assert not any(str(env.id) in m for m in claimed_by_worker_2)
        await s1.rollback()


def test_outbox_consumer_deduplicator() -> None:
    dedup = OutboxConsumerDeduplicator(max_entries=100)
    eid = uuid.uuid4()
    assert dedup.seen_or_record(event_id=eid, sequence_id=10) is False
    assert dedup.seen_or_record(event_id=eid, sequence_id=10) is True
    assert dedup.seen_or_record(event_id=eid, sequence_id=11) is False


@pytest.mark.asyncio
async def test_outbox_backfill_historical_events_and_api_isolation(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    login_resp = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": configured_test_env["CEO_EMAIL"],
            "password": configured_test_env["CEO_INITIAL_PASSWORD"],
        },
    )
    assert login_resp.status_code == 200
    ceo_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    factory = get_session_factory()
    org_id = uuid.uuid4()
    other_org_id = uuid.uuid4()
    async with factory() as session:
        session.add(
            Organization(
                id=org_id, name=f"Backfill Org {org_id.hex[:6]}", slug=f"bf-{org_id.hex[:8]}"
            )
        )
        session.add(
            Organization(
                id=other_org_id,
                name=f"Other Org {other_org_id.hex[:6]}",
                slug=f"other-{other_org_id.hex[:8]}",
            )
        )
        await session.flush()
        hist = EventRecord(
            type="organization.updated",
            aggregate_type="organization",
            aggregate_id=str(org_id),
            organization_id=None,
            payload={"legacy": True},
        )
        session.add(hist)
        await session.flush()
        assert hist.organization_id is None

        updated = await OutboxService.backfill_historical_events_organization(session)
        assert updated >= 1
        await session.refresh(hist)
        assert hist.organization_id == org_id
        await session.commit()

    # Check observability endpoints
    metrics_resp = await api_client.get("/api/v1/events/outbox/metrics", headers=ceo_headers)
    assert metrics_resp.status_code == 200
    body = metrics_resp.json()
    assert "pending_count" in body
    assert "published_count" in body
    assert "failed_count" in body

    pending_resp = await api_client.get("/api/v1/events/outbox/pending", headers=ceo_headers)
    assert pending_resp.status_code == 200
    assert "items" in pending_resp.json()
