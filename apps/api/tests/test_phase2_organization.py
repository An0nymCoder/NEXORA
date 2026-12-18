from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.database.models.audit_log import AuditLog
from app.database.models.event import EventRecord
from app.database.session import get_session_factory


async def _login_ceo(client: AsyncClient, env: dict[str, str]) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": env["CEO_EMAIL"], "password": env["CEO_INITIAL_PASSWORD"]},
    )
    assert resp.status_code == 200
    return str(resp.json()["access_token"])


@pytest.mark.asyncio
async def test_departments_and_23_agents_hierarchy(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    token = await _login_ceo(api_client, configured_test_env)
    headers = {"Authorization": f"Bearer {token}"}

    depts_resp = await api_client.get("/api/v1/departments", headers=headers)
    assert depts_resp.status_code == 200
    depts = depts_resp.json()
    assert len(depts) == 5
    management = [d for d in depts if d["slug"] == "management"]
    operational = [d for d in depts if d["is_operational"] is True]
    assert len(management) == 1
    assert management[0]["is_operational"] is False
    assert len(operational) == 4

    dev_dept = next(d for d in depts if d["slug"] == "development")
    detail_resp = await api_client.get(f"/api/v1/departments/{dev_dept['id']}", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["lead"]["slug"] == "moussa"
    assert len(detail["agents"]) == 5  # 1 lead + 4 specialists

    agents_resp = await api_client.get("/api/v1/agents", headers=headers)
    assert agents_resp.status_code == 200
    all_agents = agents_resp.json()
    assert len(all_agents) == 23
    phase_2 = [a for a in all_agents if a["phase"] == 2]
    assert len(phase_2) == 18
    assert all(a["is_enabled"] is False and a["is_executable"] is False for a in phase_2)


@pytest.mark.asyncio
async def test_authorized_updates_persist_and_emit_audit_and_events(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    token = await _login_ceo(api_client, configured_test_env)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Update organization vision
    org_patch = await api_client.patch(
        "/api/v1/organization",
        headers=headers,
        json={"vision": "Vision NEXORA Phase 2 persistée et vérifiée."},
    )
    assert org_patch.status_code == 200
    assert org_patch.json()["vision"] == "Vision NEXORA Phase 2 persistée et vérifiée."

    # 2. Update a department mission
    depts = (await api_client.get("/api/v1/departments", headers=headers)).json()
    dev_dept = next(d for d in depts if d["slug"] == "development")
    dept_patch = await api_client.patch(
        f"/api/v1/departments/{dev_dept['id']}",
        headers=headers,
        json={"mission": "Mission Dev mise à jour pour la Phase 2."},
    )
    assert dept_patch.status_code == 200
    assert dept_patch.json()["department"]["mission"] == "Mission Dev mise à jour pour la Phase 2."

    # 3. Update allowed metadata on an agent
    agents = (await api_client.get("/api/v1/agents", headers=headers)).json()
    moussa = next(a for a in agents if a["slug"] == "moussa")
    agent_patch = await api_client.patch(
        f"/api/v1/agents/{moussa['id']}",
        headers=headers,
        json={
            "mission": "Supervision technique et architecture NEXORA.",
            "responsibilities": [
                "Évaluer la faisabilité et définir l'architecture.",
                "Contrôler la qualité du code et les tests.",
            ],
        },
    )
    assert agent_patch.status_code == 200
    assert agent_patch.json()["mission"] == "Supervision technique et architecture NEXORA."
    assert agent_patch.json()["is_executable"] is False
    assert agent_patch.json()["status"] == "configured"

    # Verify PostgreSQL persistence for audit_logs and events
    factory = get_session_factory()
    async with factory() as session:
        audit_actions = {
            row[0]
            for row in (await session.execute(select(AuditLog.action))).fetchall()
        }
        event_types = {
            row[0]
            for row in (await session.execute(select(EventRecord.type))).fetchall()
        }

    assert {"organization.updated", "department.updated", "agent.updated"}.issubset(audit_actions)
    expected_events = {
        "organization.updated",
        "department.updated",
        "agent.updated",
        "audit.created",
    }
    assert expected_events.issubset(event_types)


@pytest.mark.asyncio
async def test_governance_locks_and_safe_department_deletion(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    token = await _login_ceo(api_client, configured_test_env)
    headers = {"Authorization": f"Bearer {token}"}

    depts = (await api_client.get("/api/v1/departments", headers=headers)).json()
    mgmt_dept = next(d for d in depts if d["slug"] == "management")
    dev_dept = next(d for d in depts if d["slug"] == "development")

    # Deleting management or department with agents must be blocked
    del_mgmt = await api_client.delete(f"/api/v1/departments/{mgmt_dept['id']}", headers=headers)
    assert del_mgmt.status_code == 403

    del_dev = await api_client.delete(f"/api/v1/departments/{dev_dept['id']}", headers=headers)
    assert del_dev.status_code == 409

    # Trying to activate a Phase 2 specialist or make an agent executable must be rejected (403)
    agents = (await api_client.get("/api/v1/agents", headers=headers)).json()
    specialist = next(a for a in agents if a["phase"] == 2)
    moussa = next(a for a in agents if a["slug"] == "moussa")

    forbid_enable = await api_client.patch(
        f"/api/v1/agents/{specialist['id']}",
        headers=headers,
        json={"is_enabled": True},
    )
    assert forbid_enable.status_code == 403

    forbid_exec = await api_client.patch(
        f"/api/v1/agents/{moussa['id']}",
        headers=headers,
        json={"is_executable": True},
    )
    assert forbid_exec.status_code == 403

    forbid_gov = await api_client.patch(
        f"/api/v1/agents/{moussa['id']}",
        headers=headers,
        json={"governance_rules": {"max_autonomous_level": 4}},
    )
    assert forbid_gov.status_code == 403

    # Re-fetch specialist to confirm it stayed disabled and non-executable
    refetched = (
        await api_client.get(f"/api/v1/agents/{specialist['id']}", headers=headers)
    ).json()
    assert refetched["is_enabled"] is False
    assert refetched["is_executable"] is False
    assert refetched["status"] == "disabled"
