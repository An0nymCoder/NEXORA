from __future__ import annotations

import asyncio
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from phase5_utils import (
    approve_mission,
    ceo_headers,
    complete_mission,
    create_mission,
    create_owned_organization,
    create_user_headers,
    initialize_orchestration,
)
from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.models.agent import Agent
from app.database.models.audit_log import AuditLog
from app.database.models.collaboration import (
    AgentMessage,
    CollaborationRequest,
    Orchestration,
    OrchestrationTask,
    TaskAssignment,
)
from app.database.models.department import Department
from app.database.models.event import EventRecord
from app.database.models.mission import Mission
from app.database.models.organization import Organization
from app.database.models.runtime_session import RuntimeSession
from app.database.session import close_db_engine, get_session_factory, init_db_engine
from app.main import create_app


async def _create_temp_dev_lead(slug: str) -> uuid.UUID:
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        dept = (
            await session.execute(
                select(Department).where(
                    Department.organization_id == org.id,
                    Department.slug == "development",
                )
            )
        ).scalar_one()
        agent = Agent(
            organization_id=org.id,
            department_id=dept.id,
            slug=slug,
            display_name=f"Lead Temp {slug}",
            role_title="Co-Responsable Development (Fixture)",
            mission="Fixture de test Phase 5.7.",
            responsibilities=["Coordination technique de test"],
            exclusions=[],
            governance_rules={},
            ai_routing={},
            phase=1,
            is_lead=True,
            is_enabled=True,
            is_executable=False,
            status="configured",
            reports_to_slug="awa",
        )
        session.add(agent)
        await session.commit()
        await session.refresh(agent)
        return agent.id


async def _delete_agent(agent_id: uuid.UUID) -> None:
    factory = get_session_factory()
    async with factory() as session:
        agent = (
            await session.execute(select(Agent).where(Agent.id == agent_id))
        ).scalar_one_or_none()
        if agent is not None:
            await session.delete(agent)
            await session.commit()


# ---------------------------------------------------------------------------
# SCENARIO 1 — ORCHESTRATION COMPLÈTE
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s1_full_orchestration_hierarchy_waves_idempotency_reload(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    suffix = uuid.uuid4().hex[:6]
    async with get_session_factory()() as session:
        rt_count_before = (
            await session.execute(select(func.count()).select_from(RuntimeSession))
        ).scalar_one()

    # Root mission (level 0)
    root = await create_mission(
        api_client, headers, title=f"S1 Root {suffix}", assigned_agent_slug="moussa"
    )
    # Two independent subtasks (level 1, no dep edges)
    ind_1 = await create_mission(
        api_client,
        headers,
        title=f"S1 Ind1 {suffix}",
        department_slug="audiovisual",
        assigned_agent_slug="fatou",
        parent_mission_id=uuid.UUID(root["id"]),
    )
    ind_2 = await create_mission(
        api_client,
        headers,
        title=f"S1 Ind2 {suffix}",
        department_slug="social-media",
        assigned_agent_slug="aminata",
        parent_mission_id=uuid.UUID(root["id"]),
    )
    # Sequential subtask depending on ind_1 (level 1, wave 2)
    seq_1 = await create_mission(
        api_client,
        headers,
        title=f"S1 Seq1 {suffix}",
        department_slug="opportunities",
        assigned_agent_slug="cheikh",
        parent_mission_id=uuid.UUID(root["id"]),
        depends_on_mission_ids=[uuid.UUID(ind_1["id"])],
    )
    # Cross-level dependency (level 2 child depending on root [level 0] AND seq_1 [level 1])
    cross_level = await create_mission(
        api_client,
        headers,
        title=f"S1 CrossLevel {suffix}",
        department_slug="development",
        assigned_agent_slug="moussa",
        parent_mission_id=uuid.UUID(seq_1["id"]),
        depends_on_mission_ids=[uuid.UUID(root["id"]), uuid.UUID(seq_1["id"])],
    )

    idem = f"s1-orch-{suffix}"
    orch = await initialize_orchestration(api_client, headers, root["id"], idempotency_key=idem)
    assert orch["idempotent_replay"] is False
    assert orch["task_count"] == 5

    tasks = {t["mission_id"]: t for t in orch["tasks"]}
    # Independent root + ind_1 + ind_2 are all wave 1, parallel, READY
    for mid in (root["id"], ind_1["id"], ind_2["id"]):
        assert tasks[mid]["wave"] == 1
        assert tasks[mid]["is_parallel"] is True
        assert tasks[mid]["status"] == "READY"
    # seq_1 depends on ind_1 -> wave 2, BLOCKED
    assert tasks[seq_1["id"]]["wave"] == 2
    assert tasks[seq_1["id"]]["status"] == "BLOCKED"
    assert ind_1["id"] in tasks[seq_1["id"]]["dependency_ids"]
    # cross_level depends on root (wave 1) and seq_1 (wave 2) -> wave 3, BLOCKED
    assert tasks[cross_level["id"]]["wave"] == 3
    assert tasks[cross_level["id"]]["status"] == "BLOCKED"
    assert set(tasks[cross_level["id"]]["dependency_ids"]) == {root["id"], seq_1["id"]}
    assert orch["status"] == "BLOCKED"
    assert orch["ready_count"] == 3
    assert orch["blocked_count"] == 2

    # Idempotency of second initialization (with same key AND without key)
    replay1 = await initialize_orchestration(
        api_client, headers, root["id"], idempotency_key=idem
    )
    replay2 = await initialize_orchestration(api_client, headers, root["id"])
    assert replay1["id"] == orch["id"] and replay1["idempotent_replay"] is True
    assert replay2["id"] == orch["id"] and replay2["idempotent_replay"] is True

    # Confirm no duplicate orchestration or tasks in PostgreSQL
    factory = get_session_factory()
    async with factory() as session:
        orch_count = (
            await session.execute(
                select(func.count()).select_from(Orchestration).where(
                    Orchestration.mission_id == uuid.UUID(root["id"])
                )
            )
        ).scalar_one()
        task_count = (
            await session.execute(
                select(func.count()).select_from(OrchestrationTask).where(
                    OrchestrationTask.orchestration_id == uuid.UUID(orch["id"])
                )
            )
        ).scalar_one()
        created_events = (
            await session.execute(
                select(func.count()).select_from(EventRecord).where(
                    EventRecord.type == "orchestration.created",
                    EventRecord.aggregate_id == orch["id"],
                )
            )
        ).scalar_one()
    assert orch_count == 1
    assert task_count == 5
    assert created_events == 1

    # Complete ind_1 -> seq_1 unlocks, cross_level stays BLOCKED
    await complete_mission(api_client, headers, ind_1)
    r1 = (
        await api_client.post(f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers)
    ).json()
    t1 = {t["mission_id"]: t for t in r1["tasks"]}
    assert t1[ind_1["id"]]["status"] == "COMPLETED"
    assert t1[seq_1["id"]]["status"] == "READY"
    assert t1[cross_level["id"]]["status"] == "BLOCKED"

    # Complete root -> cross_level STILL BLOCKED because seq_1 not completed
    await complete_mission(api_client, headers, root)
    r2 = (
        await api_client.post(f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers)
    ).json()
    t2 = {t["mission_id"]: t for t in r2["tasks"]}
    assert t2[cross_level["id"]]["status"] == "BLOCKED"

    # Complete seq_1 -> cross_level unlocks to READY
    await complete_mission(api_client, headers, seq_1)
    r3 = (
        await api_client.post(f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers)
    ).json()
    t3 = {t["mission_id"]: t for t in r3["tasks"]}
    assert t3[cross_level["id"]]["status"] == "READY"
    assert r3["status"] == "READY"
    assert r3["blocked_count"] == 0

    # Reload via fresh DB engine and FastAPI app
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh:
        reloaded = (
            await fresh.get(f"/api/v1/orchestrations/{orch['id']}", headers=headers)
        ).json()
        assert reloaded["status"] == "READY"
        assert reloaded["task_count"] == 5
        rt = {t["mission_id"]: t for t in reloaded["tasks"]}
        assert rt[cross_level["id"]]["status"] == "READY"
        assert rt[ind_2["id"]]["status"] == "READY"

    # Confirm zero real runtime sessions created during orchestration
    async with get_session_factory()() as session:
        rt_count = (
            await session.execute(select(func.count()).select_from(RuntimeSession))
        ).scalar_one()
    assert rt_count == rt_count_before


# ---------------------------------------------------------------------------
# SCENARIO 2 — DÉLÉGATION ENTRE LES 5 RESPONSABLES + CONCURRENCE
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s2_delegation_all_five_leads_rules_history_and_concurrency(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    lead_dept_pairs = [
        ("awa", "management"),
        ("moussa", "development"),
        ("fatou", "audiovisual"),
        ("aminata", "social-media"),
        ("cheikh", "opportunities"),
    ]
    missions_by_lead: dict[str, dict] = {}
    for slug, dept_slug in lead_dept_pairs:
        m = await create_mission(
            api_client,
            headers,
            title=f"S2 Mission {slug}",
            department_slug=dept_slug,
            assigned_agent_slug=slug,
        )
        missions_by_lead[slug] = m
        resp = await api_client.post(
            "/api/v1/assignments",
            headers=headers,
            json={"mission_id": m["id"], "agent_slug": slug, "reason": f"Init {slug}"},
        )
        assert resp.status_code == 201, f"{slug}: {resp.text}"
        assert resp.json()["agent_slug"] == slug
        assert resp.json()["status"] == "ACTIVE"

    # Refuse disabled specialist (403)
    spec_resp = await api_client.post(
        "/api/v1/assignments",
        headers=headers,
        json={"mission_id": missions_by_lead["moussa"]["id"], "agent_slug": "software-developer"},
    )
    assert spec_resp.status_code == 403

    # Refuse inactive lead (is_enabled=False)
    factory = get_session_factory()
    async with factory() as session:
        fatou = (
            await session.execute(select(Agent).where(Agent.slug == "fatou"))
        ).scalar_one()
        orig_enabled = fatou.is_enabled
        fatou.is_enabled = False
        await session.commit()
    try:
        inactive_resp = await api_client.post(
            "/api/v1/assignments",
            headers=headers,
            json={
                "mission_id": missions_by_lead["fatou"]["id"],
                "agent_slug": "fatou",
                "reason": "Test inactif",
            },
        )
        assert inactive_resp.status_code == 403
    finally:
        async with factory() as session:
            fatou = (
                await session.execute(select(Agent).where(Agent.slug == "fatou"))
            ).scalar_one()
            fatou.is_enabled = orig_enabled
            await session.commit()

    # Check if denial audit record `delegation.target.denied` was actually persisted!
    # (Known suspect: delegation_service._validate_target doesn't commit before raising)
    async with factory() as session:
        denied_audits = list(
            (
                await session.execute(
                    select(AuditLog).where(AuditLog.action == "delegation.target.denied")
                )
            ).scalars().all()
        )
    # Record finding if empty, assert in final verification after fix
    assert len(denied_audits) >= 1, "ANOMALY: delegation.target.denied audit log was rolled back!"

    # Incompatible responsibility rule: assign Fatou (audiovisual) to Moussa's dev mission
    incompat = await api_client.post(
        f"/api/v1/assignments/missions/{missions_by_lead['moussa']['id']}/reassign",
        headers=headers,
        json={"agent_slug": "fatou", "reason": "Incompatible sans CEO", "ceo_approved": False},
    )
    assert incompat.status_code == 403

    # Canonical lead enforcement: a non-canonical co-lead in development is properly refused (403)
    temp_slug = f"moussa-co-{uuid.uuid4().hex[:6]}"
    temp_agent_id = await _create_temp_dev_lead(temp_slug)
    try:
        orch_m = await create_mission(
            api_client,
            headers,
            title="S2 Orchestrated delegation",
            department_slug="development",
            assigned_agent_slug="moussa",
        )
        orch = await initialize_orchestration(api_client, headers, orch_m["id"])
        assert orch["status"] == "READY"

        non_canonical = await api_client.post(
            f"/api/v1/assignments/missions/{orch_m['id']}/reassign",
            headers=headers,
            json={"agent_slug": temp_slug, "reason": "Co-lead non canonique"},
        )
        assert non_canonical.status_code == 403
        assert "moussa" in non_canonical.json()["detail"].lower()

        # Cross-dept reassignment WITH CEO approval (moussa -> fatou)
        fatou_reassign = await api_client.post(
            f"/api/v1/assignments/missions/{orch_m['id']}/reassign",
            headers=headers,
            json={
                "agent_slug": "fatou",
                "reason": "Réattribution cross-dept validée CEO",
                "ceo_approved": True,
            },
        )
        assert fatou_reassign.status_code == 200, fatou_reassign.text
        assert fatou_reassign.json()["agent_slug"] == "fatou"

        # Verify orchestration task updated with new lead
        orch_after = (
            await api_client.get(f"/api/v1/orchestrations/{orch['id']}", headers=headers)
        ).json()
        assert orch_after["tasks"][0]["assigned_agent_slug"] == "fatou"

        # Second cross-dept reassignment WITH CEO approval (fatou -> cheikh)
        cross_reassign = await api_client.post(
            f"/api/v1/assignments/missions/{orch_m['id']}/reassign",
            headers=headers,
            json={
                "agent_slug": "cheikh",
                "reason": "Deuxième réattribution cross-dept validée CEO",
                "ceo_approved": True,
            },
        )
        assert cross_reassign.status_code == 200, cross_reassign.text
        assert cross_reassign.json()["agent_slug"] == "cheikh"

        # Verify history has 3 rows: REASSIGNED -> REASSIGNED -> ACTIVE
        hist = (
            await api_client.get(
                f"/api/v1/assignments/missions/{orch_m['id']}/history", headers=headers
            )
        ).json()
        assert [r["status"] for r in hist["items"]] == ["REASSIGNED", "REASSIGNED", "ACTIVE"]

        # Cancel active assignment -> history kept & orchestration updated to PENDING_ASSIGNMENT
        cancel = await api_client.post(
            f"/api/v1/assignments/{cross_reassign.json()['id']}/cancel",
            headers=headers,
            json={"reason": "Annulation S2"},
        )
        assert cancel.status_code == 200
        assert cancel.json()["status"] == "CANCELLED"
        orch_cancelled = (
            await api_client.get(f"/api/v1/orchestrations/{orch['id']}", headers=headers)
        ).json()
        assert orch_cancelled["status"] == "BLOCKED"
        assert orch_cancelled["pending_assignment_count"] == 1

        # Concurrent requests on the SAME assignment -> exactly ONE ACTIVE assignment
        conc_mission = await create_mission(
            api_client,
            headers,
            title="S2 Concurrent",
            department_slug="development",
            assigned_agent_slug="moussa",
        )
        await api_client.post(
            "/api/v1/assignments",
            headers=headers,
            json={"mission_id": conc_mission["id"], "agent_slug": "moussa", "reason": "Init"},
        )
        r_a, r_b = await asyncio.gather(
            api_client.post(
                f"/api/v1/assignments/missions/{conc_mission['id']}/reassign",
                headers=headers,
                json={"agent_slug": "fatou", "reason": "Concurrent A", "ceo_approved": True},
            ),
            api_client.post(
                f"/api/v1/assignments/missions/{conc_mission['id']}/reassign",
                headers=headers,
                json={"agent_slug": "cheikh", "reason": "Concurrent B", "ceo_approved": True},
            ),
        )
        assert r_a.status_code == 200, r_a.text
        assert r_b.status_code == 200, r_b.text
        async with factory() as session:
            active_rows = list(
                (
                    await session.execute(
                        select(TaskAssignment).where(
                            TaskAssignment.mission_id == uuid.UUID(conc_mission["id"]),
                            TaskAssignment.status == "ACTIVE",
                        )
                    )
                ).scalars().all()
            )
            total_rows = list(
                (
                    await session.execute(
                        select(TaskAssignment).where(
                            TaskAssignment.mission_id == uuid.UUID(conc_mission["id"])
                        )
                    )
                ).scalars().all()
            )
        assert len(active_rows) == 1, f"Double ACTIVE assignment detected: {len(active_rows)}"
        assert len(total_rows) == 3
    finally:
        # Remove dependent rows before deleting temp agent
        async with factory() as session:
            assigns = (
                await session.execute(
                    select(TaskAssignment).where(TaskAssignment.agent_id == temp_agent_id)
                )
            ).scalars().all()
            for a in assigns:
                a.agent_id = None
            tasks = (
                await session.execute(
                    select(OrchestrationTask).where(
                        OrchestrationTask.assigned_agent_id == temp_agent_id
                    )
                )
            ).scalars().all()
            for t in tasks:
                t.assigned_agent_id = None
            missions = (
                await session.execute(
                    select(Mission).where(Mission.assigned_agent_id == temp_agent_id)
                )
            ).scalars().all()
            for m in missions:
                m.assigned_agent_id = None
            await session.commit()
        await _delete_agent(temp_agent_id)


# ---------------------------------------------------------------------------
# SCENARIO 3 — COMMUNICATION INTER-AGENTS
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s3_inter_agent_communication_full_flow_and_security(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    root = await create_mission(api_client, headers, title="S3 Root Mission")
    sub = await create_mission(
        api_client,
        headers,
        title="S3 Subtask",
        parent_mission_id=uuid.UUID(root["id"]),
        department_slug="audiovisual",
        assigned_agent_slug="fatou",
    )

    # 1. Moussa sends INFORMATION_REQUEST to Fatou linked to mission + subtask
    req_key = f"s3-req-{uuid.uuid4().hex}"
    req_resp = await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": root["id"],
            "subtask_id": sub["id"],
            "sender_agent_slug": "moussa",
            "recipient_agent_slug": "fatou",
            "message_type": "INFORMATION_REQUEST",
            "content": "Pouvez-vous confirmer le format vidéo attendu ?",
            "structured_payload": {"format_question": True, "options": ["16:9", "9:16"]},
            "idempotency_key": req_key,
        },
    )
    assert req_resp.status_code == 201, req_resp.text
    msg1 = req_resp.json()
    assert msg1["subtask_id"] == sub["id"]
    assert msg1["thread_key"] == "direct:fatou:moussa"
    assert msg1["status"] == "SENT"

    # 2. Fatou receives notification (supervision unread_messages_count & event)
    sup_agents = (await api_client.get("/api/v1/supervision/agents", headers=headers)).json()
    fatou_sup = next(a for a in sup_agents["active_leads"] if a["slug"] == "fatou")
    assert fatou_sup["unread_messages_count"] >= 1

    # 3. Fatou consults message
    thread = (
        await api_client.get(
            "/api/v1/messages",
            headers=headers,
            params={"thread_key": "direct:fatou:moussa"},
        )
    ).json()
    assert any(m["id"] == msg1["id"] for m in thread["items"])

    # 4. Fatou replies to Moussa
    rep_resp = await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": root["id"],
            "subtask_id": sub["id"],
            "sender_agent_slug": "fatou",
            "recipient_agent_slug": "moussa",
            "message_type": "INFORMATION_RESPONSE",
            "content": "Format validé : 16:9 principal et 9:16 déclinaison.",
            "structured_payload": {"formats": ["16:9", "9:16"]},
            "reply_to_message_id": msg1["id"],
        },
    )
    assert rep_resp.status_code == 201, rep_resp.text
    msg2 = rep_resp.json()
    assert msg2["reply_to_message_id"] == msg1["id"]
    assert msg2["thread_key"] == "direct:fatou:moussa"

    # 5. Moussa consults reply
    thread_after = (
        await api_client.get(
            "/api/v1/messages",
            headers=headers,
            params={"thread_key": "direct:fatou:moussa"},
        )
    ).json()
    assert {m["id"] for m in thread_after["items"]} >= {msg1["id"], msg2["id"]}

    # 6. Mark msg1 & msg2 as READ
    r1 = (await api_client.post(f"/api/v1/messages/{msg1['id']}/read", headers=headers)).json()
    assert r1["marked_read"] is True and r1["message"]["status"] == "READ"
    r1_dup = (await api_client.post(f"/api/v1/messages/{msg1['id']}/read", headers=headers)).json()
    assert r1_dup["marked_read"] is False
    r2 = (await api_client.post(f"/api/v1/messages/{msg2['id']}/read", headers=headers)).json()
    assert r2["marked_read"] is True and r2["message"]["status"] == "READ"

    # 7. Reload history after DB restart
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh:
        reloaded = (
            await fresh.get(
                "/api/v1/messages",
                headers=headers,
                params={"thread_key": "direct:fatou:moussa"},
            )
        ).json()
        by_id = {m["id"]: m for m in reloaded["items"]}
        assert by_id[msg1["id"]]["status"] == "READ"
        assert by_id[msg2["id"]]["status"] == "READ"

    # Duplicate event / idempotency replay
    dup_resp = await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": root["id"],
            "subtask_id": sub["id"],
            "sender_agent_slug": "moussa",
            "recipient_agent_slug": "fatou",
            "message_type": "INFORMATION_REQUEST",
            "content": "Replay test",
            "idempotency_key": req_key,
        },
    )
    assert dup_resp.status_code == 201 and dup_resp.json()["id"] == msg1["id"]
    async with get_session_factory()() as session:
        ev_count = (
            await session.execute(
                select(func.count()).select_from(EventRecord).where(
                    EventRecord.type == "agent.message.created",
                    EventRecord.aggregate_id == msg1["id"],
                )
            )
        ).scalar_one()
    assert ev_count == 1

    # Sensitive keys check: BOTH forbidden exec/perm keys AND credential keys
    for key in ("permissions", "execute", "ceo_approval", "role"):
        bad = await api_client.post(
            "/api/v1/messages",
            headers=headers,
            json={
                "mission_id": root["id"],
                "sender_agent_slug": "moussa",
                "recipient_agent_slug": "fatou",
                "message_type": "INFORMATION_REQUEST",
                "content": "Forbidden key test",
                "structured_payload": {key: "bad"},
            },
        )
        assert bad.status_code == 400, f"Key {key} should be rejected with 400"

    # Secret/credential key test (password / api_key / secret / token)
    for sec_key in ("api_key", "password", "secret", "token"):
        sec_resp = await api_client.post(
            "/api/v1/messages",
            headers=headers,
            json={
                "mission_id": root["id"],
                "sender_agent_slug": "moussa",
                "recipient_agent_slug": "fatou",
                "message_type": "INFORMATION_REQUEST",
                "content": "Credential key test",
                "structured_payload": {sec_key: "super-sensitive-value-123"},
            },
        )
        assert sec_resp.status_code == 400, (
            f"ANOMALY: secret key '{sec_key}' was accepted ({sec_resp.status_code}) "
            f"and stored raw in AgentMessage.structured_payload!"
        )

    # Cross-org impersonation & reply_to_message_id isolation
    member_id, member_headers = await create_user_headers("member")
    owned = await create_owned_organization(member_id)
    imperson = await api_client.post(
        "/api/v1/messages",
        headers=member_headers,
        json={
            "mission_id": owned["mission_id"],
            "sender_agent_slug": owned["agent_slug"],
            "message_type": "INFORMATION_REQUEST",
            "content": "Impersonation",
        },
    )
    assert imperson.status_code == 403

    cross_org_get = await api_client.get(
        "/api/v1/messages",
        headers=member_headers,
        params={"thread_key": "direct:fatou:moussa"},
    )
    assert cross_org_get.status_code == 200
    assert cross_org_get.json()["total"] == 0

    cross_reply = await api_client.post(
        "/api/v1/messages",
        headers=member_headers,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "PROGRESS_REPORT",
            "content": "Cross-org reply_to",
            "reply_to_message_id": msg1["id"],
        },
    )
    assert cross_reply.status_code in {400, 403, 404}, (
        f"ANOMALY: cross-org reply_to_message_id allowed ({cross_reply.status_code})!"
    )


# ---------------------------------------------------------------------------
# SCENARIO 4 — COLLABORATION & GOUVERNANCE
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s4_collaboration_direct_and_ceo_governance_audit(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    _member_id, member_headers = await create_user_headers("member")
    _ai_id, ai_headers = await create_user_headers("ai_agent")
    mission = await create_mission(api_client, headers, title="S4 Collab Mission")

    # Part A: Same-department collaboration (no CEO approval required) -> direct accept & reject
    temp_slug = f"dev-peer-{uuid.uuid4().hex[:6]}"
    temp_id = await _create_temp_dev_lead(temp_slug)
    try:
        c_accept = await api_client.post(
            "/api/v1/collaborations",
            headers=headers,
            json={
                "mission_id": mission["id"],
                "requester_agent_slug": "moussa",
                "target_agent_slug": temp_slug,
                "scope": "Revue architecture interne dev (acceptée).",
                "requires_ceo_approval": False,
            },
        )
        assert c_accept.status_code == 201, c_accept.text
        assert c_accept.json()["requires_ceo_approval"] is False
        assert c_accept.json()["approval_status"] == "NOT_REQUIRED"
        assert c_accept.json()["governance_request_id"] is None

        acc = await api_client.post(
            f"/api/v1/collaborations/{c_accept.json()['id']}/respond",
            headers=headers,
            json={"decision": "accept", "reason": "Acceptation directe."},
        )
        assert acc.status_code == 200 and acc.json()["status"] == "ACCEPTED"

        # Already treated -> 409
        mod_after = await api_client.post(
            f"/api/v1/collaborations/{c_accept.json()['id']}/respond",
            headers=headers,
            json={"decision": "reject", "reason": "Modification interdite."},
        )
        assert mod_after.status_code == 409

        # Direct reject without CEO approval
        c_reject = await api_client.post(
            "/api/v1/collaborations",
            headers=headers,
            json={
                "mission_id": mission["id"],
                "requester_agent_slug": "moussa",
                "target_agent_slug": temp_slug,
                "scope": "Revue interne dev (refusée).",
                "requires_ceo_approval": False,
            },
        )
        assert c_reject.status_code == 201
        rej = await api_client.post(
            f"/api/v1/collaborations/{c_reject.json()['id']}/respond",
            headers=headers,
            json={"decision": "reject", "reason": "Refus direct."},
        )
        assert rej.status_code == 200 and rej.json()["status"] == "REJECTED"

        # Part B: Cross-department requiring CEO validation
        c_gov = await api_client.post(
            "/api/v1/collaborations",
            headers=headers,
            json={
                "mission_id": mission["id"],
                "requester_agent_slug": "moussa",
                "target_agent_slug": "fatou",
                "scope": "Co-conception vidéo produit.",
            },
        )
        assert c_gov.status_code == 201
        gov_id = c_gov.json()["governance_request_id"]
        assert gov_id is not None

        # Member and ai_agent approval attempts denied (403)
        assert (
            await api_client.post(
                f"/api/v1/governance/requests/{gov_id}/decision",
                headers=member_headers,
                json={"decision": "approve", "reason": "Bypass member"},
            )
        ).status_code == 403
        assert (
            await api_client.post(
                f"/api/v1/governance/requests/{gov_id}/decision",
                headers=ai_headers,
                json={"decision": "approve", "reason": "Bypass ai_agent"},
            )
        ).status_code == 403

        # CEO approve -> then respond accept -> then re-modify denied
        assert (
            await api_client.post(
                f"/api/v1/governance/requests/{gov_id}/decision",
                headers=headers,
                json={"decision": "approve", "reason": "OK CEO"},
            )
        ).status_code == 200
        assert (
            await api_client.post(
                f"/api/v1/governance/requests/{gov_id}/decision",
                headers=headers,
                json={"decision": "reject", "reason": "Re-decision"},
            )
        ).status_code == 409

        # Cross-dept requiring CEO validation -> CEO rejects
        c_gov_rej = await api_client.post(
            "/api/v1/collaborations",
            headers=headers,
            json={
                "mission_id": mission["id"],
                "requester_agent_slug": "aminata",
                "target_agent_slug": "cheikh",
                "scope": "Collaboration refusée CEO.",
            },
        )
        assert c_gov_rej.status_code == 201
        gov_rej_id = c_gov_rej.json()["governance_request_id"]
        ceo_rej = await api_client.post(
            f"/api/v1/governance/requests/{gov_rej_id}/decision",
            headers=headers,
            json={"decision": "reject", "reason": "Hors priorité."},
        )
        assert ceo_rej.status_code == 200
        assert ceo_rej.json()["collaboration_status"] == "REJECTED"

        # Audit & Events check
        async with get_session_factory()() as session:
            actions = {
                r[0] for r in (await session.execute(select(AuditLog.action))).fetchall()
            }
            ev_types = {
                r[0] for r in (await session.execute(select(EventRecord.type))).fetchall()
            }
        assert {
            "collaboration.requested",
            "collaboration.accepted",
            "collaboration.rejected",
            "governance.approved",
            "governance.rejected",
        }.issubset(actions)
        assert {
            "collaboration.requested",
            "collaboration.accepted",
            "collaboration.rejected",
            "governance.approval_required",
            "governance.approved",
            "governance.rejected",
        }.issubset(ev_types)
    finally:
        async with get_session_factory()() as session:
            collabs = (
                await session.execute(
                    select(CollaborationRequest).where(
                        (CollaborationRequest.requester_agent_id == temp_id)
                        | (CollaborationRequest.target_agent_id == temp_id)
                    )
                )
            ).scalars().all()
            for c in collabs:
                await session.delete(c)
            msgs = (
                await session.execute(
                    select(AgentMessage).where(
                        (AgentMessage.sender_agent_id == temp_id)
                        | (AgentMessage.recipient_agent_id == temp_id)
                    )
                )
            ).scalars().all()
            for m in msgs:
                await session.delete(m)
            await session.commit()
        await _delete_agent(temp_id)


# ---------------------------------------------------------------------------
# SCENARIO 5 — WORKFLOW COMPLET
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_s5_workflow_parallel_join_ceo_validation_and_boundaries(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    suffix = uuid.uuid4().hex[:6]

    # Sequential root -> 2 parallel (one requiring CEO approval!) -> join step depending on both
    root = await create_mission(api_client, headers, title=f"S5 Root {suffix}")
    par_a = await create_mission(
        api_client,
        headers,
        title=f"S5 ParA HumanVal {suffix}",
        department_slug="audiovisual",
        assigned_agent_slug="fatou",
        requires_ceo_approval=True,
        parent_mission_id=uuid.UUID(root["id"]),
        depends_on_mission_ids=[uuid.UUID(root["id"])],
    )
    par_b = await create_mission(
        api_client,
        headers,
        title=f"S5 ParB {suffix}",
        department_slug="social-media",
        assigned_agent_slug="aminata",
        parent_mission_id=uuid.UUID(root["id"]),
        depends_on_mission_ids=[uuid.UUID(root["id"])],
    )
    join_step = await create_mission(
        api_client,
        headers,
        title=f"S5 Join {suffix}",
        department_slug="opportunities",
        assigned_agent_slug="cheikh",
        parent_mission_id=uuid.UUID(root["id"]),
        depends_on_mission_ids=[uuid.UUID(par_a["id"]), uuid.UUID(par_b["id"])],
    )

    orch = await initialize_orchestration(api_client, headers, root["id"])
    wf_id = orch["workflow_instance_id"]
    wf = (await api_client.get(f"/api/v1/workflows/{wf_id}", headers=headers)).json()
    assert wf["step_count"] == 4
    steps = {s["mission_id"]: s for s in wf["steps"]}

    assert steps[root["id"]]["wave"] == 1 and steps[root["id"]]["status"] == "READY"
    assert steps[par_a["id"]]["wave"] == 2 and steps[par_a["id"]]["is_parallel"] is True
    assert steps[par_b["id"]]["wave"] == 2 and steps[par_b["id"]]["is_parallel"] is True
    assert steps[par_a["id"]]["status"] == "BLOCKED"
    assert steps[par_b["id"]]["status"] == "BLOCKED"
    assert steps[join_step["id"]]["wave"] == 3 and steps[join_step["id"]]["status"] == "BLOCKED"

    # Execution transitions forbidden on every step
    for forbidden_target in ("IN_PROGRESS", "COMPLETED", "FAILED"):
        r = await api_client.post(
            f"/api/v1/workflows/{wf_id}/steps/{steps[root['id']]['id']}/transition",
            headers=headers,
            json={"target_status": forbidden_target, "reason": "Interdit Phase 5"},
        )
        assert r.status_code == 409

    # Complete root -> par_b unlocks READY, par_a (requires CEO approval) becomes AWAITING_APPROVAL
    await complete_mission(api_client, headers, root)
    await api_client.post(f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers)
    wf2 = (await api_client.get(f"/api/v1/workflows/{wf_id}", headers=headers)).json()
    steps2 = {s["mission_id"]: s for s in wf2["steps"]}
    assert steps2[par_b["id"]]["status"] == "READY"
    assert steps2[par_a["id"]]["status"] == "AWAITING_APPROVAL"
    assert steps2[join_step["id"]]["status"] == "BLOCKED"

    # Attempting to bypass CEO validation by manually transitioning par_a AWAITING_APPROVAL -> READY
    bypass = await api_client.post(
        f"/api/v1/workflows/{wf_id}/steps/{steps2[par_a['id']]['id']}/transition",
        headers=headers,
        json={"target_status": "READY", "reason": "Bypass validation CEO"},
    )
    assert bypass.status_code == 409, (
        "ANOMALY: workflow step bypassed CEO approval (AWAITING_APPROVAL -> READY while "
        f"mission.status='{par_a['status']}')!"
    )

    # Approve par_a properly via CEO transition -> recompute -> par_a becomes READY
    par_a = await approve_mission(api_client, headers, par_a)
    await api_client.post(f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers)
    wf3 = (await api_client.get(f"/api/v1/workflows/{wf_id}", headers=headers)).json()
    steps3 = {s["mission_id"]: s for s in wf3["steps"]}
    assert steps3[par_a["id"]]["status"] == "READY"

    # Complete only par_a -> join_step MUST stay BLOCKED
    await complete_mission(api_client, headers, par_a)
    await api_client.post(f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers)
    wf4 = (await api_client.get(f"/api/v1/workflows/{wf_id}", headers=headers)).json()
    assert {s["mission_id"]: s for s in wf4["steps"]}[join_step["id"]]["status"] == "BLOCKED"

    # Complete par_b -> join_step unlocks READY
    await complete_mission(api_client, headers, par_b)
    await api_client.post(f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers)
    wf5 = (await api_client.get(f"/api/v1/workflows/{wf_id}", headers=headers)).json()
    steps5 = {s["mission_id"]: s for s in wf5["steps"]}
    assert steps5[join_step["id"]]["status"] == "READY"

    # Cancel join_step -> terminal, cannot transition back to READY
    cancel_step = await api_client.post(
        f"/api/v1/workflows/{wf_id}/steps/{steps5[join_step['id']]['id']}/transition",
        headers=headers,
        json={"target_status": "CANCELLED", "reason": "Annulation étape finale"},
    )
    assert cancel_step.status_code == 200
    reopen_step = await api_client.post(
        f"/api/v1/workflows/{wf_id}/steps/{steps5[join_step['id']]['id']}/transition",
        headers=headers,
        json={"target_status": "READY", "reason": "Réouverture interdite"},
    )
    assert reopen_step.status_code == 409

    # Reload after DB restart
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh:
        restored = (await fresh.get(f"/api/v1/workflows/{wf_id}", headers=headers)).json()
        rs = {s["mission_id"]: s for s in restored["steps"]}
        assert rs[join_step["id"]]["status"] == "CANCELLED"
        assert rs[par_a["id"]]["status"] == "COMPLETED"
        assert rs[par_b["id"]]["status"] == "COMPLETED"
