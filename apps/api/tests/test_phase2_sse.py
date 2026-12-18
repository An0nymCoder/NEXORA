from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.config import get_settings
from app.modules.events.event_manager import (
    acquire_sse_slot,
    get_active_sse_count,
    publish_event_to_redis,
    sse_event_stream,
)


@pytest.mark.asyncio
async def test_events_endpoints_require_auth_and_support_resync(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    assert (await api_client.get("/api/v1/events")).status_code == 401
    assert (await api_client.get("/api/v1/events/stream")).status_code == 401

    login_resp = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": configured_test_env["CEO_EMAIL"],
            "password": configured_test_env["CEO_INITIAL_PASSWORD"],
        },
    )
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Trigger an event via department update
    depts = (await api_client.get("/api/v1/departments", headers=headers)).json()
    dev = next(d for d in depts if d["slug"] == "development")
    patch_resp = await api_client.patch(
        f"/api/v1/departments/{dev['id']}",
        headers=headers,
        json={"mission": "Mission Dev vérifiée pour test SSE catch-up."},
    )
    assert patch_resp.status_code == 200

    events_resp = await api_client.get("/api/v1/events?since_sequence_id=0", headers=headers)
    assert events_resp.status_code == 200
    data = events_resp.json()
    assert data["last_sequence_id"] >= 1
    assert any(item["type"] == "department.updated" for item in data["items"])


@pytest.mark.asyncio
async def test_sse_stream_replays_and_receives_live_redis_events_and_cleans_up(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    settings = get_settings()
    disconnected = False

    async def is_disconnected() -> bool:
        return disconnected

    fake_request = SimpleNamespace(is_disconnected=is_disconnected)

    login_resp = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": configured_test_env["CEO_EMAIL"],
            "password": configured_test_env["CEO_INITIAL_PASSWORD"],
        },
    )
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Find current tip before connecting so catch-up replays deterministically
    existing = (await api_client.get("/api/v1/events?since_sequence_id=0", headers=headers)).json()
    tip_before = max(0, existing["last_sequence_id"] - 1) if existing["items"] else 0

    await acquire_sse_slot()
    stream = sse_event_stream(request=fake_request, settings=settings, last_event_id=tip_before)

    received_frames: list[str] = []
    connected_ready = asyncio.Event()
    got_live_event = asyncio.Event()

    async def _reader() -> None:
        async for frame in stream:
            received_frames.append(frame)
            if "event: connected" in frame:
                connected_ready.set()
            if "event: organization.updated" in frame:
                got_live_event.set()
                break

    reader_task = asyncio.create_task(_reader())
    await asyncio.wait_for(connected_ready.wait(), timeout=3.0)

    # Trigger live mutation -> persisted in Postgres & published to Redis
    await api_client.patch(
        "/api/v1/organization",
        headers=headers,
        json={"vision": "Vision live diffusée par SSE Redis Pub/Sub."},
    )

    await asyncio.wait_for(got_live_event.wait(), timeout=4.0)

    disconnected = True
    await asyncio.wait_for(reader_task, timeout=3.0)
    await stream.aclose()
    assert any("event: organization.updated" in f for f in received_frames)
    assert get_active_sse_count() == 0


@pytest.mark.asyncio
async def test_sse_handles_redis_errors_gracefully(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    bad_settings = settings.model_copy(update={"REDIS_URL": "redis://127.0.0.1:6399/0"})

    async def is_disconnected() -> bool:
        return False

    fake_request = SimpleNamespace(is_disconnected=is_disconnected)
    await acquire_sse_slot()
    stream = sse_event_stream(request=fake_request, settings=bad_settings, last_event_id=None)

    frames: list[str] = []
    async for frame in stream:
        frames.append(frame)

    assert any("event: connected" in f for f in frames)
    assert any("event: system.health_changed" in f for f in frames)
    degraded_frame = next(f for f in frames if "event: system.health_changed" in f)
    data_line = next(line for line in degraded_frame.splitlines() if line.startswith("data: "))
    payload = json.loads(data_line.removeprefix("data: "))
    assert payload["status"] == "degraded"
    assert get_active_sse_count() == 0

    # Also verify publish_event_to_redis degrades safely when Redis fails
    async def broken_publish(*args, **kwargs):
        raise RedisConnectionError("simulated outage")

    import redis.asyncio as aioredis

    monkeypatch.setattr(aioredis.Redis, "publish", broken_publish)
    ok = await publish_event_to_redis(
        SimpleNamespace(
            type="organization.updated",
            sequence_id=999,
            model_dump_json=lambda: "{}",
        ),
        settings,
    )
    assert ok is False
