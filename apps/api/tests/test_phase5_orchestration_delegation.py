from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from phase5_utils import (
    ceo_headers,
    complete_mission,
    create_mission,
    create_parallel_orchestration_fixture,
    create_user_headers,
    initialize_orchestration,
)
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.agent import Agent
from app.database.models.mission import Mission, MissionDependency
from app.database.models.organization import Organization
from app.database.models.skill import MissionSkillSelection, Skill
from app.database.session import close_db_engine, get_session_factory, init_db_engine
from app.main import create_app
from app.modules.phase5.orchestrator import build_deterministic_dag, load_dependency_edges


@pytest.mark.asyncio
async def test_orchestration_waves_dependencies_idempotency_and_restart(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    fixture = await create_parallel_orchestration_fixture(api_client, headers)
    root = fixture["root"]
    child_a = fixture["child_a"]
    child_b = fixture["child_b"]
    grandchild = fixture["grandchild"]

    key = f"orch-{uuid.uuid4().hex}"
    orch = await initialize_orchestration(
        api_client, headers, root["id"], idempotency_key=key
    )
    assert orch["mission_id"] == root["id"]
    assert orch["strategy"] == "dependency_wave"
    assert orch["task_count"] == 4
    assert orch["idempotent_replay"] is False
    tasks_by_mission = {t["mission_id"]: t for t in orch["tasks"]}

    root_task = tasks_by_mission[root["id"]]
    child_a_task = tasks_by_mission[child_a["id"]]
    child_b_task = tasks_by_mission[child_b["id"]]
    grandchild_task = tasks_by_mission[grandchild["id"]]
    assert root_task["wave"] == 1
    assert root_task["status"] == "READY"
    assert child_a_task["wave"] == 2 and child_a_task["is_parallel"] is True
    assert child_b_task["wave"] == 2 and child_b_task["is_parallel"] is True
    assert child_a_task["status"] == "BLOCKED"
    assert child_b_task["status"] == "BLOCKED"
    assert grandchild_task["wave"] == 3
    assert grandchild_task["is_parallel"] is False
    assert grandchild_task["status"] == "BLOCKED"
    assert root["id"] in child_a_task["dependency_ids"]
    assert child_a["id"] in grandchild_task["dependency_ids"]
    assert orch["status"] == "BLOCKED"
    assert orch["ready_count"] == 1
    assert orch["blocked_count"] == 3

    # Repeat initialization is idempotent and returns the same persisted orchestration.
    replay = await initialize_orchestration(
        api_client, headers, root["id"], idempotency_key=key
    )
    assert replay["id"] == orch["id"]
    assert replay["idempotent_replay"] is True

    # Same idempotency key on another mission is a conflict.
    conflict = await api_client.post(
        "/api/v1/orchestrations",
        headers=headers,
        json={"mission_id": child_b["id"], "idempotency_key": key},
    )
    assert conflict.status_code == 409

    # Header Idempotency-Key is also respected by a second mission.
    other_root = await create_mission(api_client, headers)
    header_key = f"header-{uuid.uuid4().hex}"
    header_resp = await api_client.post(
        "/api/v1/orchestrations",
        headers={**headers, "Idempotency-Key": header_key},
        json={"mission_id": other_root["id"]},
    )
    assert header_resp.status_code == 200
    assert header_resp.json()["idempotency_key"] == header_key

    # Dependencies unlock deterministically after prerequisite completion.
    await complete_mission(api_client, headers, root)
    recompute = await api_client.post(
        f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers
    )
    assert recompute.status_code == 200, recompute.text
    after_root = {t["mission_id"]: t for t in recompute.json()["tasks"]}
    assert after_root[root["id"]]["status"] == "COMPLETED"
    assert after_root[child_a["id"]]["status"] == "READY"
    assert after_root[child_b["id"]]["status"] == "READY"
    assert after_root[grandchild["id"]]["status"] == "BLOCKED"

    await complete_mission(api_client, headers, {**child_a, "status": "planned"})
    recompute2 = await api_client.post(
        f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers
    )
    assert recompute2.status_code == 200
    detail = recompute2.json()
    after_child_a = {t["mission_id"]: t for t in detail["tasks"]}
    assert after_child_a[grandchild["id"]]["status"] == "READY"
    assert detail["status"] == "READY"
    assert detail["ready_count"] == 2
    assert detail["blocked_count"] == 0

    # Listing and mission lookup.
    listing = await api_client.get(
        "/api/v1/orchestrations", headers=headers, params={"mission_id": root["id"]}
    )
    assert listing.status_code == 200
    assert listing.json()["total"] >= 1
    by_mission = await api_client.get(
        f"/api/v1/orchestrations/mission/{root['id']}", headers=headers
    )
    assert by_mission.status_code == 200
    assert by_mission.json()["id"] == orch["id"]

    # Restart resilience: fresh app + fresh engine reads the same persisted state.
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh_client:
        restored = await fresh_client.get(
            f"/api/v1/orchestrations/{orch['id']}", headers=headers
        )
        assert restored.status_code == 200
        restored_body = restored.json()
        assert restored_body["task_count"] == 4
        restored_tasks = {t["mission_id"]: t for t in restored_body["tasks"]}
        assert restored_tasks[grandchild["id"]]["status"] == "READY"


@pytest.mark.asyncio
async def test_orchestration_rejects_unapproved_unknown_no_lead_and_cycle(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)

    # Unknown mission -> 404.
    unknown = await api_client.post(
        "/api/v1/orchestrations",
        headers=headers,
        json={"mission_id": str(uuid.uuid4())},
    )
    assert unknown.status_code == 404

    # Unapproved mission (awaiting CEO approval) -> 409 and audit record.
    unapproved = await create_mission(
        api_client, headers, requires_ceo_approval=True, title="Mission non approuvée"
    )
    assert unapproved["status"] == "awaiting_approval"
    denied = await api_client.post(
        "/api/v1/orchestrations",
        headers=headers,
        json={"mission_id": unapproved["id"]},
    )
    assert denied.status_code == 409
    assert "approuvée" in denied.json()["detail"]

    # Root mission without any valid active lead available -> 409.
    no_lead_mission = await create_mission(api_client, headers, title="Mission sans lead")
    factory = get_session_factory()
    async with factory() as session:
        agent = (
            await session.execute(select(Agent).where(Agent.slug == "moussa"))
        ).scalar_one()
        original_status = agent.status
        agent.status = "offline"
        await session.commit()
    try:
        no_lead = await api_client.post(
            "/api/v1/orchestrations",
            headers=headers,
            json={"mission_id": no_lead_mission["id"]},
        )
        assert no_lead.status_code == 409
        assert "responsable" in no_lead.json()["detail"]
    finally:
        async with factory() as session:
            agent = (
                await session.execute(select(Agent).where(Agent.slug == "moussa"))
            ).scalar_one()
            agent.status = original_status
            await session.commit()

    # Cyclic dependencies persisted in DB are rejected both by API and pure DAG builder.
    cycle_root = await create_mission(api_client, headers, title="Cycle root")
    cycle_child = await create_mission(
        api_client,
        headers,
        title="Cycle child",
        parent_mission_id=uuid.UUID(cycle_root["id"]),
    )
    async with factory() as session:
        session.add(
            MissionDependency(
                mission_id=uuid.UUID(cycle_root["id"]),
                depends_on_mission_id=uuid.UUID(cycle_child["id"]),
            )
        )
        session.add(
            MissionDependency(
                mission_id=uuid.UUID(cycle_child["id"]),
                depends_on_mission_id=uuid.UUID(cycle_root["id"]),
            )
        )
        await session.commit()

    cycle_resp = await api_client.post(
        "/api/v1/orchestrations",
        headers=headers,
        json={"mission_id": cycle_root["id"]},
    )
    assert cycle_resp.status_code == 409
    assert "cycle" in cycle_resp.json()["detail"].lower()

    async with factory() as session:
        missions = list(
            (
                await session.execute(
                    select(Mission).where(
                        Mission.id.in_(
                            [uuid.UUID(cycle_root["id"]), uuid.UUID(cycle_child["id"])]
                        )
                    )
                )
            ).scalars().all()
        )
        edges = await load_dependency_edges(session, [m.id for m in missions])
        with pytest.raises(ValueError):
            build_deterministic_dag(missions, edges)


@pytest.mark.asyncio
async def test_delegation_assign_reassign_history_denials_and_skill_gate(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(
        api_client, headers, title="Mission délégation", department_slug="development"
    )

    # Initial assignment to the department lead.
    first = await api_client.post(
        "/api/v1/assignments",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "agent_slug": "moussa",
            "reason": "Attribution initiale de test.",
            "idempotency_key": f"assign-{uuid.uuid4().hex}",
        },
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["agent_slug"] == "moussa"
    assert first_body["status"] == "ACTIVE"

    # Idempotent replay of the same assignment key returns the same record.
    replay_resp = await api_client.post(
        "/api/v1/assignments",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "agent_slug": "moussa",
            "reason": "Rejeu idempotent.",
            "idempotency_key": "ignored-different-key",
        },
    )
    assert replay_resp.status_code == 201
    assert replay_resp.json()["id"] == first_body["id"]

    # Reassigning to the same agent is a no-op.
    same = await api_client.post(
        f"/api/v1/assignments/missions/{mission['id']}/reassign",
        headers=headers,
        json={"agent_slug": "moussa", "reason": "Même agent."},
    )
    assert same.status_code == 200
    assert same.json()["id"] == first_body["id"]

    # Cross-department reassignment without explicit CEO approval -> 403.
    refused = await api_client.post(
        f"/api/v1/assignments/missions/{mission['id']}/reassign",
        headers=headers,
        json={"agent_slug": "fatou", "reason": "Changement transversal.", "ceo_approved": False},
    )
    assert refused.status_code == 403
    assert "CEO" in refused.json()["detail"]

    # Cross-department reassignment with CEO approval -> 200 and history preserved.
    reassigned = await api_client.post(
        f"/api/v1/assignments/missions/{mission['id']}/reassign",
        headers=headers,
        json={"agent_slug": "fatou", "reason": "Changement transversal.", "ceo_approved": True},
    )
    assert reassigned.status_code == 200, reassigned.text
    assert reassigned.json()["agent_slug"] == "fatou"
    history = await api_client.get(
        f"/api/v1/assignments/missions/{mission['id']}/history", headers=headers
    )
    assert history.status_code == 200
    statuses = [row["status"] for row in history.json()["items"]]
    assert statuses == ["REASSIGNED", "ACTIVE"]

    # Cancelling the active assignment keeps append-only history and leaves no active row.
    cancel = await api_client.post(
        f"/api/v1/assignments/{reassigned.json()['id']}/cancel",
        headers=headers,
        json={"reason": "Annulation demandée par le CEO."},
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"
    second_cancel = await api_client.post(
        f"/api/v1/assignments/{reassigned.json()['id']}/cancel",
        headers=headers,
        json={"reason": "Deuxième annulation."},
    )
    assert second_cancel.status_code == 409

    # Specialist agents remain forbidden.
    specialist = await api_client.post(
        "/api/v1/assignments",
        headers=headers,
        json={"mission_id": mission["id"], "agent_slug": "software-developer"},
    )
    assert specialist.status_code == 403

    # Unavailable agent status blocks delegation with 409.
    unavailable_mission = await create_mission(api_client, headers)
    factory = get_session_factory()
    async with factory() as session:
        agent = (
            await session.execute(select(Agent).where(Agent.slug == "moussa"))
        ).scalar_one()
        original_status = agent.status
        agent.status = "unavailable"
        await session.commit()
    try:
        blocked_agent = await api_client.post(
            "/api/v1/assignments",
            headers=headers,
            json={"mission_id": unavailable_mission["id"], "agent_slug": "moussa"},
        )
        assert blocked_agent.status_code == 409
        assert "indisponible" in blocked_agent.json()["detail"]
    finally:
        async with factory() as session:
            agent = (
                await session.execute(select(Agent).where(Agent.slug == "moussa"))
            ).scalar_one()
            agent.status = original_status
            await session.commit()

    # Mission skill selections must reference APPROVED, untampered skills.
    skill_mission = await create_mission(api_client, headers)
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        skill = Skill(
            organization_id=org.id,
            slug=f"unapproved-{uuid.uuid4().hex[:10]}",
            name="Skill non approuvé",
            description="Skill de test sans approbation.",
            domain="development",
            category="test",
            source_group="phase5-tests",
            source_relative_path="skills/unapproved/SKILL.md",
            canonical_source_path="/tmp/unapproved/SKILL.md",
            status="DISCOVERED",
            risk_level="high",
            sha256_digest="a" * 64,
        )
        session.add(skill)
        await session.flush()
        session.add(
            MissionSkillSelection(
                mission_id=uuid.UUID(skill_mission["id"]),
                skill_id=skill.id,
                sha256_verified="a" * 64,
                workspace_projection_path=f"workspaces/{skill_mission['id']}/skills/test",
                selection_rationale="Sélection de test non approuvée.",
            )
        )
        await session.commit()

    skill_blocked = await api_client.post(
        "/api/v1/assignments",
        headers=headers,
        json={"mission_id": skill_mission["id"], "agent_slug": "moussa"},
    )
    assert skill_blocked.status_code == 409
    assert "APPROVED" in skill_blocked.json()["detail"]

    # Member lacks delegation:write and cannot assign; read is allowed.
    _member_id, member_headers = await create_user_headers("member")
    member_list = await api_client.get("/api/v1/assignments", headers=member_headers)
    assert member_list.status_code == 200
    member_assign = await api_client.post(
        "/api/v1/assignments",
        headers=member_headers,
        json={"mission_id": mission["id"], "agent_slug": "moussa"},
    )
    assert member_assign.status_code == 403

    # Member cannot read another organization's orchestration resource (org isolation).
    orch_resp = await api_client.post(
        "/api/v1/orchestrations",
        headers=headers,
        json={"mission_id": (await create_mission(api_client, headers))["id"]},
    )
    assert orch_resp.status_code == 200
    member_orch = await api_client.get(
        f"/api/v1/orchestrations/{orch_resp.json()['id']}", headers=member_headers
    )
    assert member_orch.status_code == 403
    member_orch_list = await api_client.get("/api/v1/orchestrations", headers=member_headers)
    assert member_orch_list.status_code == 200
    assert member_orch_list.json()["total"] == 0
