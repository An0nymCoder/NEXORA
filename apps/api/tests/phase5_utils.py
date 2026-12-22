from __future__ import annotations

import uuid
from typing import Any

from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.models.agent import Agent
from app.database.models.department import Department
from app.database.models.mission import Mission
from app.database.models.organization import Organization
from app.database.models.rbac import Role, UserRole
from app.database.session import get_session_factory
from app.repositories.user_repository import UserRepository


async def login_ceo(client: AsyncClient, env: dict[str, str]) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": env["CEO_EMAIL"], "password": env["CEO_INITIAL_PASSWORD"]},
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["access_token"])


async def ceo_headers(client: AsyncClient, env: dict[str, str]) -> dict[str, str]:
    token = await login_ceo(client, env)
    return {"Authorization": f"Bearer {token}"}


async def create_user_headers(role: str = "member") -> tuple[uuid.UUID, dict[str, str]]:
    """Create a persisted user with the given role and return signed JWT headers."""
    email = f"phase5-{role}-{uuid.uuid4().hex[:10]}@nexora.dev"
    factory = get_session_factory()
    async with factory() as session:
        repo = UserRepository(session)
        user = await repo.create(
            email=email,
            full_name=f"Phase5 {role}",
            password_hash=hash_password("Phase5-Strong-Password-2026!"),
            role=role,
        )
        role_row = (
            await session.execute(select(Role).where(Role.name == role))
        ).scalar_one_or_none()
        if role_row is not None:
            session.add(UserRole(user_id=user.id, role_id=role_row.id))
        await session.commit()
        await session.refresh(user)
        user_id = user.id
    token, _, _ = create_access_token(
        subject=str(user_id),
        email=email,
        role=role,
        settings=get_settings(),
    )
    return user_id, {"Authorization": f"Bearer {token}"}


async def create_owned_organization(user_id: uuid.UUID) -> dict[str, str]:
    """Create a secondary organization owned by a non-CEO user for isolation tests."""
    suffix = uuid.uuid4().hex[:10]
    factory = get_session_factory()
    async with factory() as session:
        org = Organization(
            slug=f"phase5-org-{suffix}",
            name=f"Organisation test {suffix}",
            vision="Organisation isolée de test Phase 5.",
            owner_user_id=user_id,
            status="active",
        )
        session.add(org)
        await session.flush()
        dept = Department(
            organization_id=org.id,
            slug="development",
            name="Développement test",
            mission="Département isolé de test.",
            color_hex="#8b7cf6",
            is_operational=True,
        )
        session.add(dept)
        await session.flush()
        lead_slug = f"lead-{suffix}"
        agent = Agent(
            organization_id=org.id,
            department_id=dept.id,
            slug=lead_slug,
            display_name="Lead test",
            role_title="Responsable test",
            mission="Préparation de test.",
            responsibilities=["Préparer les missions de test"],
            exclusions=[],
            governance_rules={},
            ai_routing={},
            phase=1,
            is_lead=True,
            is_enabled=True,
            is_executable=False,
            status="configured",
            reports_to_slug=None,
        )
        session.add(agent)
        await session.flush()
        mission = Mission(
            organization_id=org.id,
            department_id=dept.id,
            assigned_agent_id=agent.id,
            created_by_user_id=user_id,
            title=f"Mission isolée {suffix}",
            description="Mission d'organisation secondaire.",
            objective="Tester l'isolation multi-organisation.",
            original_ceo_request="Vérifier l'isolation Phase 5.",
            priority="normal",
            status="planned",
            expected_result="",
            requires_ceo_approval=False,
            approval_notes="",
        )
        session.add(mission)
        await session.commit()
        return {
            "organization_id": str(org.id),
            "department_id": str(dept.id),
            "agent_id": str(agent.id),
            "agent_slug": lead_slug,
            "mission_id": str(mission.id),
        }


async def create_mission(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    title: str | None = None,
    department_slug: str = "development",
    assigned_agent_slug: str = "moussa",
    requires_ceo_approval: bool = False,
    parent_mission_id: uuid.UUID | None = None,
    depends_on_mission_ids: list[uuid.UUID] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": title or f"Mission Phase 5 {uuid.uuid4().hex[:8]}",
        "objective": "Objectif de préparation Phase 5.",
        "original_ceo_request": "Préparer une mission sans exécution réelle.",
        "department_slug": department_slug,
        "assigned_agent_slug": assigned_agent_slug,
        "requires_ceo_approval": requires_ceo_approval,
        "priority": "normal",
        "expected_deliverables": ["Livrable préparé"],
        "acceptance_criteria": ["Critère vérifié"],
    }
    if parent_mission_id is not None:
        payload["parent_mission_id"] = str(parent_mission_id)
    if depends_on_mission_ids:
        payload["depends_on_mission_ids"] = [str(mid) for mid in depends_on_mission_ids]
    resp = await client.post("/api/v1/missions", headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def transition_mission(
    client: AsyncClient,
    headers: dict[str, str],
    mission_id: str,
    target_status: str,
    **extra: Any,
) -> dict[str, Any]:
    resp = await client.post(
        f"/api/v1/missions/{mission_id}/transition",
        headers=headers,
        json={"target_status": target_status, **extra},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def approve_mission(
    client: AsyncClient, headers: dict[str, str], mission: dict[str, Any]
) -> dict[str, Any]:
    if mission["status"] == "awaiting_approval":
        detail = await transition_mission(
            client,
            headers,
            mission["id"],
            "queued",
            ceo_approved=True,
            note="Approuvée par le CEO pour préparation Phase 5.",
        )
        return detail["mission"]
    return mission


async def complete_mission(
    client: AsyncClient, headers: dict[str, str], mission: dict[str, Any]
) -> dict[str, Any]:
    current = mission["status"]
    if current == "awaiting_approval":
        mission = await approve_mission(client, headers, mission)
        current = mission["status"]
    if current == "planned":
        detail = await transition_mission(client, headers, mission["id"], "queued")
        mission = detail["mission"]
        current = mission["status"]
    if current == "queued":
        detail = await transition_mission(client, headers, mission["id"], "running")
        mission = detail["mission"]
        current = mission["status"]
    if current == "running":
        detail = await transition_mission(
            client,
            headers,
            mission["id"],
            "review",
            execution_summary="Préparation contrôlée, aucune exécution réelle.",
        )
        mission = detail["mission"]
        current = mission["status"]
    if current == "review":
        detail = await transition_mission(
            client,
            headers,
            mission["id"],
            "completed",
            deliverable_refs=[
                {
                    "label": "Livrable de test",
                    "location": "docs/phase5/livrable-test.md",
                    "kind": "document",
                }
            ],
        )
        mission = detail["mission"]
    return mission


async def create_parallel_orchestration_fixture(
    client: AsyncClient,
    headers: dict[str, str],
) -> dict[str, Any]:
    """Root mission -> two parallel children -> one dependent grandchild."""
    root = await create_mission(
        client,
        headers,
        title=f"Root orchestration {uuid.uuid4().hex[:8]}",
        department_slug="development",
        assigned_agent_slug="moussa",
    )
    child_a = await create_mission(
        client,
        headers,
        title=f"Child A {uuid.uuid4().hex[:8]}",
        department_slug="audiovisual",
        assigned_agent_slug="fatou",
        parent_mission_id=uuid.UUID(root["id"]),
        depends_on_mission_ids=[uuid.UUID(root["id"])],
    )
    child_b = await create_mission(
        client,
        headers,
        title=f"Child B {uuid.uuid4().hex[:8]}",
        department_slug="social-media",
        assigned_agent_slug="aminata",
        parent_mission_id=uuid.UUID(root["id"]),
        depends_on_mission_ids=[uuid.UUID(root["id"])],
    )
    grandchild = await create_mission(
        client,
        headers,
        title=f"Grandchild {uuid.uuid4().hex[:8]}",
        department_slug="opportunities",
        assigned_agent_slug="cheikh",
        parent_mission_id=uuid.UUID(root["id"]),
        depends_on_mission_ids=[uuid.UUID(child_a["id"])],
    )
    return {
        "root": root,
        "child_a": child_a,
        "child_b": child_b,
        "grandchild": grandchild,
    }


async def initialize_orchestration(
    client: AsyncClient,
    headers: dict[str, str],
    mission_id: str,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"mission_id": mission_id, "strategy": "dependency_wave"}
    if idempotency_key:
        payload["idempotency_key"] = idempotency_key
    resp = await client.post("/api/v1/orchestrations", headers=headers, json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()
