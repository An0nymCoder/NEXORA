from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

from app.core.security import hash_password
from app.database.models.agent import Agent
from app.database.models.organization import Organization
from app.database.models.user import User
from app.database.session import get_session_factory
from app.services.virtual_office_service import resolve_visual_state


async def _login_ceo(api_client: AsyncClient, urls: dict[str, str]) -> str:
    resp = await api_client.post(
        "/api/v1/auth/login",
        json={"email": urls["CEO_EMAIL"], "password": urls["CEO_INITIAL_PASSWORD"]},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_resolve_visual_state_explicit_mapping() -> None:
    org_id = uuid.uuid4()
    dept_id = uuid.uuid4()

    disabled_ag = Agent(
        organization_id=org_id,
        department_id=dept_id,
        slug="spec-1",
        display_name="Spec 1",
        role_title="Specialist",
        is_enabled=False,
        is_executable=False,
        status="ready",
    )
    state, _ = resolve_visual_state(
        agent=disabled_ag,
        runtime_state=None,
        active_mission_status="running",
        has_active_collaboration=True,
        has_pending_awa_plan=True,
        has_completed_mission=True,
        has_failed_mission=False,
    )
    assert state == "DISABLED"

    offline_ag = Agent(
        organization_id=org_id,
        department_id=dept_id,
        slug="moussa",
        display_name="Moussa",
        role_title="Lead",
        is_enabled=True,
        is_executable=False,
        status="offline",
    )
    state_off, _ = resolve_visual_state(
        agent=offline_ag,
        runtime_state=None,
        active_mission_status=None,
        has_active_collaboration=False,
        has_pending_awa_plan=False,
        has_completed_mission=False,
        has_failed_mission=False,
    )
    assert state_off == "OFFLINE"

    active_ag = Agent(
        organization_id=org_id,
        department_id=dept_id,
        slug="awa",
        display_name="Awa",
        role_title="Assistant",
        is_enabled=True,
        is_executable=False,
        status="ready",
    )
    assert (
        resolve_visual_state(
            agent=active_ag,
            runtime_state="PAUSED",
            active_mission_status="running",
            has_active_collaboration=False,
            has_pending_awa_plan=False,
            has_completed_mission=False,
            has_failed_mission=False,
        )[0]
        == "PAUSED"
    )
    assert (
        resolve_visual_state(
            agent=active_ag,
            runtime_state=None,
            active_mission_status="awaiting_approval",
            active_mission_execution_readiness="awaiting_execution_auth",
            has_active_collaboration=False,
            has_pending_awa_plan=False,
            has_completed_mission=False,
            has_failed_mission=False,
        )[0]
        == "WAITING"
    )
    assert (
        resolve_visual_state(
            agent=active_ag,
            runtime_state=None,
            active_mission_status=None,
            has_active_collaboration=True,
            has_pending_awa_plan=False,
            has_completed_mission=False,
            has_failed_mission=False,
        )[0]
        == "COLLABORATING"
    )
    assert (
        resolve_visual_state(
            agent=active_ag,
            runtime_state=None,
            active_mission_status=None,
            has_active_collaboration=False,
            has_pending_awa_plan=True,
            has_completed_mission=False,
            has_failed_mission=False,
        )[0]
        == "PLANNING"
    )


@pytest.mark.asyncio
async def test_virtual_office_endpoints_and_security_locks(
    api_client: AsyncClient, test_env_urls: dict[str, str]
) -> None:
    # Unauthenticated access rejected
    unauth = await api_client.get("/api/v1/virtual-office/overview")
    assert unauth.status_code == 401

    token = await _login_ceo(api_client, test_env_urls)
    headers = {"Authorization": f"Bearer {token}"}

    ov_resp = await api_client.get("/api/v1/virtual-office/overview", headers=headers)
    assert ov_resp.status_code == 200
    ov = ov_resp.json()

    # Security locks preserved
    assert ov["phase6_execution_locked"] is True
    assert ov["runtime_enabled"] is False
    assert ov["planning_enabled"] is False
    assert ov["skills_script_execution_enabled"] is False

    # 3-floor spaces + 5 enabled leads + 18 disabled specialists
    space_ids = {s["id"] for s in ov["spaces"]}
    assert {
        "ceo-office",
        "awa-office",
        "dept-development",
        "dept-audiovisual",
        "dept-social-media",
        "dept-opportunities",
        "collaboration-hub",
        "operations-center",
        "rd-laboratory",
    }.issubset(space_ids)

    leads = [a for a in ov["agents"] if a["is_lead"]]
    specialists = [a for a in ov["agents"] if not a["is_lead"]]
    assert len(leads) == 5
    assert all(a["is_executable"] is False for a in leads)
    assert len(specialists) == 18
    assert all(a["visual_state"] == "DISABLED" for a in specialists)

    # Meeting rooms reflect real DB state (occupied only when backed by a CollaborationRequest)
    rooms_resp = await api_client.get("/api/v1/virtual-office/rooms", headers=headers)
    assert rooms_resp.status_code == 200
    rooms = rooms_resp.json()
    assert len(rooms) == 3
    assert all(r["status"] in {"available", "occupied"} for r in rooms)
    for r in rooms:
        if r["status"] == "occupied":
            assert r["collaboration_id"] is not None

    # Agent detail & missing agent 404
    awa_id = leads[0]["id"]
    detail_resp = await api_client.get(
        f"/api/v1/virtual-office/agents/{awa_id}", headers=headers
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["agent"]["id"] == awa_id

    missing_resp = await api_client.get(
        f"/api/v1/virtual-office/agents/{uuid.uuid4()}", headers=headers
    )
    assert missing_resp.status_code == 404

    # Activity & Departments endpoints
    act_resp = await api_client.get("/api/v1/virtual-office/activity", headers=headers)
    assert act_resp.status_code == 200
    depts_resp = await api_client.get("/api/v1/virtual-office/departments", headers=headers)
    assert depts_resp.status_code == 200
    assert len(depts_resp.json()) >= 5


@pytest.mark.asyncio
async def test_virtual_office_multi_org_isolation_and_rbac(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    other_org_id = uuid.uuid4()
    other_user_id = uuid.uuid4()

    async with factory() as session:
        other_user = User(
            id=other_user_id,
            email="other-virtual@nexora.dev",
            full_name="Other Org User",
            password_hash=hash_password("Other-Org-Pass-2026!"),
            role="operator",
            is_active=True,
            is_superuser=False,
        )
        session.add(other_user)
        await session.flush()

        other_org = Organization(
            id=other_org_id,
            name="Isolated Org",
            slug="isolated-org",
            vision="Isolated",
            owner_user_id=other_user_id,
        )
        session.add(other_org)
        await session.commit()

    login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "other-virtual@nexora.dev", "password": "Other-Org-Pass-2026!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    # Operator role without supervision:read is rejected (403 RBAC boundary)
    ov = await api_client.get(
        "/api/v1/virtual-office/overview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert ov.status_code == 403
