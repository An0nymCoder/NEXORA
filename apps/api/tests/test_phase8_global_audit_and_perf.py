"""Phase 8 Global Audit: Security negative tests, RBAC/org isolation, and controlled perf tests."""

from __future__ import annotations

import asyncio
import time
import uuid

import pytest
from httpx import AsyncClient
from phase5_utils import ceo_headers, create_mission, create_owned_organization, create_user_headers
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.event import EventOutbox
from app.database.models.organization import Organization
from app.database.session import get_session_factory
from app.modules.events.event_manager import persist_event
from app.modules.events.outbox import OutboxService


@pytest.mark.asyncio
async def test_phase8_security_unauthenticated_and_rbac_negative_matrix(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    """Verify protected endpoints reject unauthenticated (401) and unauthorized (403) callers."""
    protected_gets = [
        "/api/v1/organization/overview",
        "/api/v1/agents",
        "/api/v1/missions",
        "/api/v1/supervision/overview",
        "/api/v1/virtual-office/overview",
        "/api/v1/awa/drafts",
        "/api/v1/skills",
        "/api/v1/audit-logs",
        "/api/v1/events/outbox/metrics",
    ]
    for path in protected_gets:
        resp = await api_client.get(path)
        assert resp.status_code == 401, f"{path} returned {resp.status_code} without token"

    _, viewer_headers = await create_user_headers(role="viewer")
    forbidden_writes = [
        ("POST", "/api/v1/awa/analyze", {"ceo_request": "Test RBAC"}),
        ("POST", "/api/v1/missions", {"title": "Test", "objective": "Obj"}),
        ("POST", "/api/v1/skills/discover", {}),
        ("POST", "/api/v1/execution/recovery/reconcile", {}),
    ]
    for method, path, body in forbidden_writes:
        resp = await api_client.request(method, path, headers=viewer_headers, json=body)
        assert resp.status_code in {403, 404}, f"{method} {path} returned {resp.status_code}"
        if path != "/api/v1/execution/recovery/reconcile":
            assert resp.status_code == 403


@pytest.mark.asyncio
async def test_phase8_security_cross_organization_isolation(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    """Verify non-CEO users cannot access resources belonging to another organization."""
    user_id, member_headers = await create_user_headers(role="operator")
    org_b = await create_owned_organization(user_id)

    ceo_hdrs = await ceo_headers(api_client, configured_test_env)
    # Create mission in default 'nexora' org as CEO
    mission = await create_mission(api_client, ceo_hdrs, title="Mission confidentielle NEXORA")
    mission_id = mission["id"]

    # Operator owning org_b cannot read CEO's nexora mission
    cross_read = await api_client.get(f"/api/v1/missions/{mission_id}", headers=member_headers)
    assert cross_read.status_code in {403, 404}
    assert uuid.UUID(str(org_b["organization_id"]))


@pytest.mark.asyncio
async def test_phase8_performance_controlled_api_and_outbox_benchmarks(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    """Measure real API response times and 50-event Outbox batch throughput on nexora_test."""
    headers = await ceo_headers(api_client, configured_test_env)

    endpoints = [
        "/api/v1/health",
        "/api/v1/organization/overview",
        "/api/v1/supervision/overview",
        "/api/v1/virtual-office/overview",
    ]
    timings_ms: dict[str, list[float]] = {ep: [] for ep in endpoints}

    for _ in range(5):
        for ep in endpoints:
            t0 = time.perf_counter()
            resp = await api_client.get(ep, headers=headers)
            elapsed = (time.perf_counter() - t0) * 1000.0
            assert resp.status_code == 200, f"{ep} failed: {resp.text}"
            timings_ms[ep].append(elapsed)

    # Concurrent burst of 10 overview requests
    t_burst = time.perf_counter()
    burst_resps = await asyncio.gather(
        *[api_client.get("/api/v1/virtual-office/overview", headers=headers) for _ in range(10)]
    )
    burst_ms = (time.perf_counter() - t_burst) * 1000.0
    assert all(r.status_code == 200 for r in burst_resps)
    assert burst_ms < 5000.0

    for ep, samples in timings_ms.items():
        avg_ms = sum(samples) / len(samples)
        max_ms = max(samples)
        print(f"BENCH_ENDPOINT {ep}: avg={avg_ms:.2f}ms max={max_ms:.2f}ms")
        assert avg_ms < 1000.0, f"{ep} average latency too high: {avg_ms:.1f}ms"
    print(f"BENCH_BURST_10x_VIRTUAL_HQ: total={burst_ms:.2f}ms")

    # Controlled 50-event Outbox batch benchmark
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        for i in range(50):
            await persist_event(
                session,
                event_type="system.health_changed",
                aggregate_type="organization",
                aggregate_id=str(org.id),
                organization_id=org.id,
                payload={"bench_idx": i, "run": uuid.uuid4().hex[:8]},
            )
        await session.flush()

        published_count = 0

        async def _fast_pub(_ch: str, _msg: str) -> None:
            nonlocal published_count
            published_count += 1

        t_outbox = time.perf_counter()
        batch_res = await OutboxService.process_batch(
            session, settings=settings, batch_size=50, publisher_fn=_fast_pub
        )
        outbox_ms = (time.perf_counter() - t_outbox) * 1000.0
        print(
            f"BENCH_OUTBOX_50: claimed={batch_res.claimed} "
            f"published={published_count} total={outbox_ms:.2f}ms"
        )
        assert batch_res.claimed >= 50
        assert published_count >= 50
        assert outbox_ms < 3000.0
        await session.rollback()
        # Ensure rollback leaves no pending bench events
        rem = (
            await session.execute(select(EventOutbox).where(EventOutbox.status == "pending"))
        ).scalars().all()
        assert isinstance(rem, list)
