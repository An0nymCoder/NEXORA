from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.models.rbac import Role, UserRole
from app.database.session import get_session_factory
from app.repositories.user_repository import UserRepository


@pytest.mark.asyncio
async def test_rbac_blocks_unauthorized_member_and_ai_agent_roles(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    settings = get_settings()
    factory = get_session_factory()

    async with factory() as session:
        repo = UserRepository(session)
        member = await repo.get_by_email("viewer@nexora.dev")
        if member is None:
            member = await repo.create(
                email="viewer@nexora.dev",
                full_name="Human Viewer",
                password_hash=hash_password("Viewer-Pass-2026!"),
                role="member",
            )
            member_role = (
                await session.execute(select(Role).where(Role.name == "member"))
            ).scalar_one()
            session.add(UserRole(user_id=member.id, role_id=member_role.id))
        ai_identity = await repo.get_by_email("awa-identity@nexora.dev")
        if ai_identity is None:
            ai_identity = await repo.create(
                email="awa-identity@nexora.dev",
                full_name="Awa AI Identity",
                password_hash=hash_password("Agent-Locked-Pass-2026!"),
                role="ai_agent",
            )
            ai_role = (
                await session.execute(select(Role).where(Role.name == "ai_agent"))
            ).scalar_one()
            session.add(UserRole(user_id=ai_identity.id, role_id=ai_role.id))
        await session.commit()
        await session.refresh(member)
        await session.refresh(ai_identity)

    member_token, _, _ = create_access_token(
        subject=str(member.id),
        email=member.email,
        role=member.role,
        settings=settings,
    )
    ai_token, _, _ = create_access_token(
        subject=str(ai_identity.id),
        email=ai_identity.email,
        role=ai_identity.role,
        settings=settings,
    )

    # Member without org ownership cannot read org departments, mutate, or read audit logs
    ceo_login = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": configured_test_env["CEO_EMAIL"],
            "password": configured_test_env["CEO_INITIAL_PASSWORD"],
        },
    )
    assert ceo_login.status_code == 200
    ceo_depts = await api_client.get(
        "/api/v1/departments",
        headers={"Authorization": f"Bearer {ceo_login.json()['access_token']}"},
    )
    assert ceo_depts.status_code == 200
    dept_id = ceo_depts.json()[0]["id"]

    depts_resp = await api_client.get(
        "/api/v1/departments",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert depts_resp.status_code == 403

    member_patch = await api_client.patch(
        f"/api/v1/departments/{dept_id}",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"mission": "Tentative non autorisée"},
    )
    assert member_patch.status_code == 403

    member_audit = await api_client.get(
        "/api/v1/audit-logs",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert member_audit.status_code == 403

    # AI agent role has zero admin/org permissions
    ai_org = await api_client.get(
        "/api/v1/organization/overview",
        headers={"Authorization": f"Bearer {ai_token}"},
    )
    assert ai_org.status_code == 403

    ai_patch = await api_client.patch(
        f"/api/v1/departments/{dept_id}",
        headers={"Authorization": f"Bearer {ai_token}"},
        json={"mission": "Tentative agent IA"},
    )
    assert ai_patch.status_code == 403


@pytest.mark.asyncio
async def test_audit_logs_pagination_and_filters(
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
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Ensure unauthenticated access is rejected
    assert (await api_client.get("/api/v1/audit-logs")).status_code == 401

    resp = await api_client.get(
        "/api/v1/audit-logs?page=1&page_size=5&status=success",
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["page"] == 1
    assert body["page_size"] == 5
    assert body["total"] >= 1
    assert len(body["items"]) <= 5
    assert all(item["status"] == "success" for item in body["items"])

    denied_resp = await api_client.get(
        "/api/v1/audit-logs?action=auth.permission.denied",
        headers=headers,
    )
    assert denied_resp.status_code == 200
    assert denied_resp.json()["total"] >= 1
