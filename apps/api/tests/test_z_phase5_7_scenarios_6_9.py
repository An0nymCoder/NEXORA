from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from phase5_utils import (
    ceo_headers,
    create_mission,
    create_owned_organization,
    create_user_headers,
    initialize_orchestration,
)
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.models.agent import Agent
from app.database.models.collaboration import (
    AgentMessage,
    CollaborationRequest,
    GovernanceRequest,
    Orchestration,
    OrchestrationTask,
    TaskAssignment,
    WorkflowInstance,
    WorkflowStep,
)
from app.database.models.event import EventRecord
from app.database.models.mission import Mission
from app.database.models.organization import Organization
from app.database.session import close_db_engine, get_session_factory, init_db_engine
from app.main import create_app
from app.modules.events.event_manager import (
    get_active_sse_count,
    persist_event,
    publish_event_to_redis,
    sse_event_stream,
)


# ---------------------------------------------------------------------------
# SCENARIO 6 — SUPERVISION CEO (API vs PostgreSQL truth)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s6_supervision_matches_postgresql_and_no_cross_org_event_leak(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    member_id, member_headers = await create_user_headers("member")
    owned = await create_owned_organization(member_id)

    # Create data in default NEXORA org
    mission = await create_mission(api_client, headers, title="S6 Nexora Mission")
    orch = await initialize_orchestration(api_client, headers, mission["id"])
    await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "sender_agent_slug": "moussa",
            "recipient_agent_slug": "fatou",
            "message_type": "INFORMATION_REQUEST",
            "content": "S6 message",
        },
    )
    await api_client.post(
        "/api/v1/collaborations",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "requester_agent_slug": "moussa",
            "target_agent_slug": "fatou",
            "scope": "S6 collab",
        },
    )

    # Create an event in the SECONDARY organization
    await api_client.post(
        "/api/v1/messages",
        headers=member_headers,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "PROGRESS_REPORT",
            "content": "SECRET SECONDARY ORG MESSAGE EVENT",
            "recipient_user_id": str(member_id),
        },
    )

    overview = (await api_client.get("/api/v1/supervision/overview", headers=headers)).json()
    agents_resp = (await api_client.get("/api/v1/supervision/agents", headers=headers)).json()
    missions_api = (await api_client.get("/api/v1/missions", headers=headers)).json()
    assigns_api = (await api_client.get("/api/v1/assignments", headers=headers)).json()
    collabs_api = (await api_client.get("/api/v1/collaborations", headers=headers)).json()
    gov_api = (await api_client.get("/api/v1/governance/requests", headers=headers)).json()
    wf_api = (await api_client.get("/api/v1/workflows", headers=headers)).json()
    all_agents_api = (await api_client.get("/api/v1/agents", headers=headers)).json()

    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        db_missions = (
            await session.execute(
                select(func.count()).select_from(Mission).where(Mission.organization_id == org.id)
            )
        ).scalar_one()
        db_orchs = (
            await session.execute(
                select(func.count())
                .select_from(Orchestration)
                .where(Orchestration.organization_id == org.id)
            )
        ).scalar_one()
        db_wfs = (
            await session.execute(
                select(func.count())
                .select_from(WorkflowInstance)
                .where(WorkflowInstance.organization_id == org.id)
            )
        ).scalar_one()
        db_active_assigns = (
            await session.execute(
                select(func.count())
                .select_from(TaskAssignment)
                .where(
                    TaskAssignment.organization_id == org.id,
                    TaskAssignment.status == "ACTIVE",
                )
            )
        ).scalar_one()
        db_pending_collabs = (
            await session.execute(
                select(func.count())
                .select_from(CollaborationRequest)
                .where(
                    CollaborationRequest.organization_id == org.id,
                    CollaborationRequest.status == "PENDING",
                )
            )
        ).scalar_one()
        db_pending_gov = (
            await session.execute(
                select(func.count())
                .select_from(GovernanceRequest)
                .where(
                    GovernanceRequest.organization_id == org.id,
                    GovernanceRequest.status == "PENDING",
                )
            )
        ).scalar_one()
        db_ready_tasks = (
            await session.execute(
                select(func.count())
                .select_from(OrchestrationTask)
                .where(
                    OrchestrationTask.organization_id == org.id,
                    OrchestrationTask.status == "READY",
                )
            )
        ).scalar_one()
        db_specialists = list(
            (
                await session.execute(
                    select(Agent).where(Agent.organization_id == org.id, Agent.phase > 1)
                )
            ).scalars().all()
        )

    assert overview["organization_id"] == str(org.id)
    assert overview["missions_total"] == db_missions
    assert overview["orchestrations_total"] == db_orchs
    assert overview["workflows_total"] == db_wfs
    assert overview["active_assignments"] == db_active_assigns
    assert overview["pending_collaborations"] == db_pending_collabs
    assert overview["pending_governance_requests"] == db_pending_gov
    assert overview["missions_ready_for_execution"] == db_ready_tasks
    assert overview["enabled_leads"] == 5
    assert overview["disabled_specialists"] == 18
    assert len(db_specialists) == 18
    assert all(not s.is_enabled and not s.is_executable for s in db_specialists)
    assert agents_resp["disabled_specialists_count"] == 18
    assert agents_resp["disabled_specialists_enabled_count"] == 0
    assert len([a for a in all_agents_api if a["phase"] == 2]) == 18
    assert sum(overview["missions_by_status"].values()) == overview["missions_total"]
    assert wf_api["total"] >= db_wfs
    assert missions_api["total"] >= db_missions
    assert assigns_api["total"] >= db_active_assigns
    assert collabs_api["total"] >= db_pending_collabs
    assert gov_api["total"] >= db_pending_gov
    assert orch["id"] is not None

    # Regression: mission.created events must resolve organization_id and appear in overview
    assert any(
        ev["type"] == "mission.created"
        and ev["aggregate_id"] == mission["id"]
        and ev["organization_id"] == str(org.id)
        for ev in overview["recent_events"]
    )

    # Check that default org's recent_events does NOT leak secondary org events!
    leaked = [
        ev
        for ev in overview["recent_events"]
        if ev.get("organization_id") == owned["organization_id"]
    ]
    assert not leaked, (
        f"ANOMALY: SupervisionService.overview().recent_events leaked {len(leaked)} "
        "event(s) from another organization!"
    )


# ---------------------------------------------------------------------------
# SCENARIO 7 — TEMPS RÉEL, SSE, REDIS, REPLAY & ISOLATION
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s7_sse_persist_replay_dedup_org_isolation_and_window(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    settings = get_settings()
    ceo_hdrs = await ceo_headers(api_client, configured_test_env)
    member_id, member_hdrs = await create_user_headers("member")
    owned = await create_owned_organization(member_id)
    other_id, other_hdrs = await create_user_headers("member")
    _other_owned = await create_owned_organization(other_id)

    # Snapshot sequence cursor before creating S7 events (shared session DB may hold >200 events)
    async with get_session_factory()() as session:
        s7_start_seq = (
            await session.execute(select(func.max(EventRecord.sequence_id)))
        ).scalar_one() or 0

    # 1. Create an event in CEO org (nexora) and an event in member's org
    m_ceo = await create_mission(api_client, ceo_hdrs, title="S7 CEO Mission")
    m_member_ev = await api_client.post(
        "/api/v1/messages",
        headers=member_hdrs,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "PROGRESS_REPORT",
            "content": "S7 member event",
            "recipient_user_id": str(member_id),
        },
    )
    assert m_member_ev.status_code == 201

    # Verify REST /events org isolation
    ceo_events = (
        await api_client.get(
            f"/api/v1/events?since_sequence_id={s7_start_seq}&limit=200", headers=ceo_hdrs
        )
    ).json()
    member_events = (
        await api_client.get(
            f"/api/v1/events?since_sequence_id={s7_start_seq}&limit=200", headers=member_hdrs
        )
    ).json()
    other_events = (
        await api_client.get(
            f"/api/v1/events?since_sequence_id={s7_start_seq}&limit=200", headers=other_hdrs
        )
    ).json()

    assert ceo_events["last_sequence_id"] >= 1
    assert any(
        e["aggregate_id"] == m_ceo["id"] or e["payload"].get("mission_id") == m_ceo["id"]
        for e in ceo_events["items"]
    )
    # Member must ONLY receive events of their own org
    assert all(
        e["organization_id"] == owned["organization_id"] for e in member_events["items"]
    )
    assert not any(
        e["aggregate_id"] == m_ceo["id"] or e["payload"].get("mission_id") == m_ceo["id"]
        for e in member_events["items"]
    )
    # Other member must receive 0 events from member's org or CEO's org
    assert not any(
        e["organization_id"] == owned["organization_id"] for e in other_events["items"]
    )
    assert not any(
        e["aggregate_id"] == m_ceo["id"] or e["payload"].get("mission_id") == m_ceo["id"]
        for e in other_events["items"]
    )

    # 2. Verify live SSE receives event + org isolation + disconnect + reconnect with Last-Event-ID
    member_org_uuid = uuid.UUID(owned["organization_id"])
    last_seq_before = member_events["last_sequence_id"]

    # Disconnect simulation: publish 2 events while disconnected
    await api_client.post(
        "/api/v1/messages",
        headers=member_hdrs,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "PROGRESS_REPORT",
            "content": "S7 missed event 1",
            "recipient_user_id": str(member_id),
        },
    )
    await api_client.post(
        "/api/v1/messages",
        headers=ceo_hdrs,
        json={
            "mission_id": m_ceo["id"],
            "sender_agent_slug": "moussa",
            "recipient_agent_slug": "fatou",
            "message_type": "INFORMATION_REQUEST",
            "content": "S7 ceo event should be filtered out for member",
        },
    )
    await api_client.post(
        "/api/v1/messages",
        headers=member_hdrs,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "PROGRESS_REPORT",
            "content": "S7 missed event 2",
            "recipient_user_id": str(member_id),
        },
    )

    disconnected = False

    async def is_disconnected() -> bool:
        return disconnected

    fake_req = SimpleNamespace(is_disconnected=is_disconnected)
    stream = sse_event_stream(
        request=fake_req,
        settings=settings,
        last_event_id=last_seq_before,
        allowed_organization_ids={member_org_uuid},
    )
    received: list[dict] = []
    live_done = asyncio.Event()
    connected_ev = asyncio.Event()

    async def _consume() -> None:
        async for frame in stream:
            if "event: connected" in frame:
                connected_ev.set()
                continue
            if "event: heartbeat" in frame:
                continue
            data_line = next((ln for ln in frame.splitlines() if ln.startswith("data: ")), None)
            if data_line:
                env = json.loads(data_line.removeprefix("data: "))
                received.append(env)
                if env["type"] == "agent.message.created" and len(received) >= 3:
                    live_done.set()
                    break

    task = asyncio.create_task(_consume())
    await asyncio.wait_for(connected_ev.wait(), timeout=3.0)
    # Publish a live event after catch-up
    await api_client.post(
        "/api/v1/messages",
        headers=member_hdrs,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "PROGRESS_REPORT",
            "content": "S7 live event 3",
            "recipient_user_id": str(member_id),
        },
    )
    await asyncio.wait_for(live_done.wait(), timeout=4.0)
    disconnected = True
    await asyncio.wait_for(task, timeout=3.0)
    await stream.aclose()

    seqs = [ev["sequence_id"] for ev in received]
    # Strictly increasing => zero duplicates
    assert seqs == sorted(set(seqs)), f"Duplicate or out-of-order SSE events: {seqs}"
    # Strictly scoped to member's org
    assert all(ev["organization_id"] == owned["organization_id"] for ev in received)
    assert len(received) == 3
    assert get_active_sse_count() == 0

    # 3. Check >100 missed events catch-up window!
    factory = get_session_factory()
    async with factory() as session:
        base_seq = (
            await session.execute(select(func.max(EventRecord.sequence_id)))
        ).scalar_one() or 0
        for i in range(120):
            await persist_event(
                session,
                event_type="agent.message.created",
                aggregate_type="agent_message",
                aggregate_id=str(uuid.uuid4()),
                organization_id=member_org_uuid,
                payload={"batch_index": i},
            )
        await session.commit()

    disconnected2 = False

    async def is_disc2() -> bool:
        return disconnected2

    fake_req2 = SimpleNamespace(is_disconnected=is_disc2)
    stream2 = sse_event_stream(
        request=fake_req2,
        settings=settings,
        last_event_id=base_seq,
        allowed_organization_ids={member_org_uuid},
    )
    caught_up: list[int] = []
    conn2 = asyncio.Event()

    async def _consume2() -> None:
        async for frame in stream2:
            if "event: connected" in frame:
                conn2.set()
                continue
            if "event: heartbeat" in frame:
                continue
            data_line = next((ln for ln in frame.splitlines() if ln.startswith("data: ")), None)
            if data_line:
                env = json.loads(data_line.removeprefix("data: "))
                caught_up.append(env["sequence_id"])
                if len(caught_up) >= 120:
                    break

    task2 = asyncio.create_task(_consume2())
    try:
        await asyncio.wait_for(conn2.wait(), timeout=3.0)
        await asyncio.sleep(0.6)
    finally:
        disconnected2 = True
        await asyncio.wait_for(task2, timeout=3.0)
        await stream2.aclose()

    assert len(caught_up) == 120, (
        f"ANOMALY (SSE catch-up window): only {len(caught_up)}/120 missed events replayed "
        "(hard limit=100 drops tail events when a live event arrives next)!"
    )


# ---------------------------------------------------------------------------
# SCENARIO 8 — SÉCURITÉ & RBAC EXHAUSTIF
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s8_rbac_matrix_all_roles_and_bypass_attempts(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    ceo_hdrs = await ceo_headers(api_client, configured_test_env)
    member_id, member_hdrs = await create_user_headers("member")
    _other_id, other_hdrs = await create_user_headers("member")
    _ai_id, ai_hdrs = await create_user_headers("ai_agent")
    owned = await create_owned_organization(member_id)

    m_ceo = await create_mission(api_client, ceo_hdrs, title="S8 CEO Mission")
    orch = await initialize_orchestration(api_client, ceo_hdrs, m_ceo["id"])
    wf_id = orch["workflow_instance_id"]
    wf = (await api_client.get(f"/api/v1/workflows/{wf_id}", headers=ceo_hdrs)).json()
    step_id = wf["steps"][0]["id"]
    assigns = (await api_client.get("/api/v1/assignments", headers=ceo_hdrs)).json()["items"]
    assign_id = next(a["id"] for a in assigns if a["mission_id"] == m_ceo["id"])
    collab = (
        await api_client.post(
            "/api/v1/collaborations",
            headers=ceo_hdrs,
            json={
                "mission_id": m_ceo["id"],
                "requester_agent_slug": "awa",
                "target_agent_slug": "moussa",
                "scope": "S8 collab",
            },
        )
    ).json()
    gov_id = collab["governance_request_id"]
    msg = (
        await api_client.post(
            "/api/v1/messages",
            headers=ceo_hdrs,
            json={
                "mission_id": owned["mission_id"],
                "message_type": "SYSTEM_NOTIFICATION",
                "content": "Private msg for member",
                "recipient_user_id": str(member_id),
            },
        )
    ).json()

    # 1. ai_agent denied on ALL Phase 5 endpoints
    ai_checks = [
        ("get", "/api/v1/orchestrations", None),
        ("post", "/api/v1/orchestrations", {"mission_id": m_ceo["id"]}),
        ("get", "/api/v1/assignments", None),
        ("post", "/api/v1/assignments", {"mission_id": m_ceo["id"], "agent_slug": "moussa"}),
        ("get", "/api/v1/messages", None),
        (
            "post",
            "/api/v1/messages",
            {"mission_id": m_ceo["id"], "message_type": "PROGRESS_REPORT", "content": "x"},
        ),
        ("get", "/api/v1/collaborations", None),
        (
            "post",
            "/api/v1/collaborations",
            {
                "mission_id": m_ceo["id"],
                "requester_agent_slug": "awa",
                "target_agent_slug": "moussa",
                "scope": "x",
            },
        ),
        ("get", "/api/v1/workflows", None),
        (
            "post",
            f"/api/v1/workflows/{wf_id}/steps/{step_id}/transition",
            {"target_status": "BLOCKED", "reason": "x"},
        ),
        ("get", "/api/v1/governance/requests", None),
        (
            "post",
            f"/api/v1/governance/requests/{gov_id}/decision",
            {"decision": "approve", "reason": "x"},
        ),
        ("post", f"/api/v1/governance/missions/{m_ceo['id']}/cancel", {"reason": "x"}),
        ("get", "/api/v1/supervision/overview", None),
        ("get", "/api/v1/supervision/agents", None),
    ]
    for method, path, body in ai_checks:
        fn = getattr(api_client, method)
        r = await (
            fn(path, headers=ai_hdrs, json=body)
            if body is not None
            else fn(path, headers=ai_hdrs)
        )
        assert r.status_code == 403, f"ai_agent allowed {method.upper()} {path}: {r.status_code}"

    # 2. member denied on write/admin/cross-org endpoints
    member_denied = [
        ("post", "/api/v1/orchestrations", {"mission_id": m_ceo["id"]}),
        ("post", f"/api/v1/orchestrations/{orch['id']}/recompute", {}),
        ("post", "/api/v1/assignments", {"mission_id": m_ceo["id"], "agent_slug": "moussa"}),
        (
            "post",
            f"/api/v1/assignments/missions/{m_ceo['id']}/reassign",
            {"agent_slug": "fatou", "ceo_approved": True},
        ),
        ("post", f"/api/v1/assignments/{assign_id}/cancel", {"reason": "x"}),
        (
            "post",
            f"/api/v1/collaborations/{collab['id']}/respond",
            {"decision": "accept", "reason": "x"},
        ),
        (
            "post",
            f"/api/v1/workflows/{wf_id}/steps/{step_id}/transition",
            {"target_status": "BLOCKED", "reason": "x"},
        ),
        (
            "post",
            f"/api/v1/governance/requests/{gov_id}/decision",
            {"decision": "approve", "reason": "x"},
        ),
        ("post", f"/api/v1/governance/missions/{m_ceo['id']}/block", {"reason": "x"}),
        ("post", f"/api/v1/governance/missions/{m_ceo['id']}/unblock", {"reason": "x"}),
        ("post", f"/api/v1/governance/missions/{m_ceo['id']}/cancel", {"reason": "x"}),
        ("get", f"/api/v1/orchestrations/{orch['id']}", None),
        ("get", f"/api/v1/workflows/{wf_id}", None),
        ("get", f"/api/v1/collaborations/{collab['id']}", None),
        ("get", "/api/v1/supervision/overview", None),
        ("get", "/api/v1/supervision/agents", None),
    ]
    for method, path, body in member_denied:
        fn = getattr(api_client, method)
        r = await (
            fn(path, headers=member_hdrs, json=body)
            if body is not None
            else fn(path, headers=member_hdrs)
        )
        assert r.status_code == 403, f"member allowed {method.upper()} {path}: {r.status_code}"

    # 3. Private message access denied to third-party member
    assert (
        await api_client.post(f"/api/v1/messages/{msg['id']}/read", headers=other_hdrs)
    ).status_code == 403
    other_list = (await api_client.get("/api/v1/messages", headers=other_hdrs)).json()
    assert msg["id"] not in {item["id"] for item in other_list["items"]}

    # 4. No role-modification endpoint exists
    assert (
        await api_client.patch(
            f"/api/v1/users/{member_id}", headers=member_hdrs, json={"role": "ceo"}
        )
    ).status_code in {404, 405}

    # 5. Direct execution trigger endpoints do not exist
    for path in (
        f"/api/v1/orchestrations/{orch['id']}/execute",
        f"/api/v1/workflows/{wf_id}/execute",
        f"/api/v1/missions/{m_ceo['id']}/execute",
    ):
        assert (await api_client.post(path, headers=ceo_hdrs, json={})).status_code in {404, 405}

    # 6. Disabled specialist cannot be enabled via Phase 5 or assigned
    spec = await api_client.post(
        "/api/v1/assignments",
        headers=ceo_hdrs,
        json={"mission_id": m_ceo["id"], "agent_slug": "software-developer"},
    )
    assert spec.status_code == 403


# ---------------------------------------------------------------------------
# SCENARIO 9 — COHÉRENCE, CONCURRENCE & RÉSILIENCE
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s9_resilience_concurrency_redis_outage_and_rollback(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ceo_hdrs = await ceo_headers(api_client, configured_test_env)
    m = await create_mission(api_client, ceo_hdrs, title="S9 Resilience Mission")

    # 1. Concurrent orchestration initializations -> exactly 1 orchestration persisted
    r1, r2 = await asyncio.gather(
        api_client.post(
            "/api/v1/orchestrations",
            headers=ceo_hdrs,
            json={"mission_id": m["id"], "strategy": "dependency_wave"},
        ),
        api_client.post(
            "/api/v1/orchestrations",
            headers=ceo_hdrs,
            json={"mission_id": m["id"], "strategy": "dependency_wave"},
        ),
    )
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]
    assert sorted([r1.json()["idempotent_replay"], r2.json()["idempotent_replay"]]) == [
        False,
        True,
    ]
    orch_id = r1.json()["id"]
    wf_id = r1.json()["workflow_instance_id"]

    # 2. Double submission of same workflow step transition with idempotency key (concurrent)
    wf = (await api_client.get(f"/api/v1/workflows/{wf_id}", headers=ceo_hdrs)).json()
    step_id = wf["steps"][0]["id"]
    tr_key = f"s9-tr-{uuid.uuid4().hex}"
    t1, t2 = await asyncio.gather(
        api_client.post(
            f"/api/v1/workflows/{wf_id}/steps/{step_id}/transition",
            headers=ceo_hdrs,
            json={
                "target_status": "ASSIGNED",
                "reason": "Concurrent tr",
                "idempotency_key": tr_key,
            },
        ),
        api_client.post(
            f"/api/v1/workflows/{wf_id}/steps/{step_id}/transition",
            headers=ceo_hdrs,
            json={
                "target_status": "ASSIGNED",
                "reason": "Concurrent tr",
                "idempotency_key": tr_key,
            },
        ),
    )
    assert t1.status_code == 200 and t2.status_code == 200
    assert t1.json()["transition"]["id"] == t2.json()["transition"]["id"]

    # 3. Concurrent governance decisions -> exactly 1 succeeds (200), 1 conflicts (409)
    collab = (
        await api_client.post(
            "/api/v1/collaborations",
            headers=ceo_hdrs,
            json={
                "mission_id": m["id"],
                "requester_agent_slug": "moussa",
                "target_agent_slug": "fatou",
                "scope": "S9 concurrent gov",
            },
        )
    ).json()
    gov_id = collab["governance_request_id"]
    g1, g2 = await asyncio.gather(
        api_client.post(
            f"/api/v1/governance/requests/{gov_id}/decision",
            headers=ceo_hdrs,
            json={"decision": "approve", "reason": "Concurrent approve"},
        ),
        api_client.post(
            f"/api/v1/governance/requests/{gov_id}/decision",
            headers=ceo_hdrs,
            json={"decision": "reject", "reason": "Concurrent reject"},
        ),
    )
    assert sorted([g1.status_code, g2.status_code]) == [200, 409]

    # 4. Redis outage during mutation -> DB transaction still commits & API returns 201!
    import redis.asyncio as aioredis

    async def broken_publish(*args, **kwargs):
        raise RedisConnectionError("simulated redis outage")

    monkeypatch.setattr(aioredis.Redis, "publish", broken_publish)
    msg_outage = await api_client.post(
        "/api/v1/messages",
        headers=ceo_hdrs,
        json={
            "mission_id": m["id"],
            "sender_agent_slug": "moussa",
            "recipient_agent_slug": "fatou",
            "message_type": "INFORMATION_REQUEST",
            "content": "Message during Redis outage",
        },
    )
    assert msg_outage.status_code == 201
    msg_id = msg_outage.json()["id"]
    async with get_session_factory()() as session:
        persisted = (
            await session.execute(select(AgentMessage).where(AgentMessage.id == uuid.UUID(msg_id)))
        ).scalar_one_or_none()
        ev = (
            await session.execute(
                select(EventRecord).where(
                    EventRecord.type == "agent.message.created",
                    EventRecord.aggregate_id == msg_id,
                )
            )
        ).scalar_one_or_none()
    assert persisted is not None
    assert ev is not None

    # 5. Direct publish_event_to_redis returns False gracefully on outage
    ok = await publish_event_to_redis(
        SimpleNamespace(
            type="agent.message.created",
            sequence_id=999999,
            model_dump_json=lambda: "{}",
        ),
        get_settings(),
    )
    assert ok is False

    # 6. Rollback after error leaves no partial orchestration/task/workflow rows
    m_extra = await create_mission(api_client, ceo_hdrs, title="S9 Rollback Extra Mission")
    factory = get_session_factory()
    async with factory() as session:
        before_tasks = (
            await session.execute(select(func.count()).select_from(OrchestrationTask))
        ).scalar_one()
        before_wfs = (
            await session.execute(select(func.count()).select_from(WorkflowStep))
        ).scalar_one()
        # Simulate failure mid-transaction with a valid new task row
        try:
            session.add(
                OrchestrationTask(
                    organization_id=(
                        await session.execute(
                            select(Organization.id).where(Organization.slug == "nexora")
                        )
                    ).scalar_one(),
                    orchestration_id=uuid.UUID(orch_id),
                    mission_id=uuid.UUID(m_extra["id"]),
                    status="READY",
                    wave=1,
                    is_parallel=False,
                    dependency_ids=[],
                    external_dependency_ids=[],
                )
            )
            await session.flush()
            raise RuntimeError("Simulated crash mid-transaction")
        except RuntimeError:
            await session.rollback()
        after_tasks = (
            await session.execute(select(func.count()).select_from(OrchestrationTask))
        ).scalar_one()
        after_wfs = (
            await session.execute(select(func.count()).select_from(WorkflowStep))
        ).scalar_one()
    assert after_tasks == before_tasks
    assert after_wfs == before_wfs

    # 7. Restart recovery preserves consistency between mission, orchestration and workflow
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh:
        o_resp = (await fresh.get(f"/api/v1/orchestrations/{orch_id}", headers=ceo_hdrs)).json()
        w_resp = (await fresh.get(f"/api/v1/workflows/{wf_id}", headers=ceo_hdrs)).json()
        assert o_resp["tasks"][0]["status"] == w_resp["steps"][0]["status"]
