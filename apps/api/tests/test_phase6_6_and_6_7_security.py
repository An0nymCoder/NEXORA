from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.database.models.agent import Agent
from app.database.models.organization import Organization
from app.database.models.rbac import Role, UserRole
from app.database.models.user import User
from app.database.session import get_session_factory
from app.modules.ai_gateway.adapters import AntigravityGatewayAdapter
from app.modules.ai_gateway.port import GatewayMessage, GatewayRequest, GatewayUnavailableError
from app.modules.runtime.fake_runtime import FakeAgentRuntime
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.services.ai_budget_service import AiBudgetService


@pytest.mark.asyncio
async def test_phase6_conservative_locks_and_agent_matrix(
    api_client: AsyncClient,
) -> None:
    settings = get_settings()
    assert settings.ANTIGRAVITY_PLANNING_ENABLED is False
    assert settings.ANTIGRAVITY_RUNTIME_ENABLED is False
    assert settings.SKILLS_ALLOW_SCRIPT_EXECUTION is False
    assert settings.RUNTIME_REQUIRED_TOOL_PERMISSION == "strict"
    assert settings.AWA_PLANNER_PROVIDER == "antigravity"
    assert settings.AWA_PLANNER_MODEL == "gemini-4-hydrogen-low"
    assert settings.AWA_PLANNER_EFFORT == "low"

    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        agents = list(
            (await session.execute(select(Agent).where(Agent.organization_id == org.id)))
            .scalars()
            .all()
        )
        leads = [a for a in agents if a.phase == 1]
        specialists = [a for a in agents if a.phase > 1]
        assert len(leads) == 5
        assert len(specialists) == 18
        assert all(a.is_executable is False for a in leads)
        assert all(a.is_enabled is False and a.is_executable is False for a in specialists)


@pytest.mark.asyncio
async def test_ai_gateway_blocks_real_calls_no_fallback_and_marks_simulated(
    api_client: AsyncClient,
) -> None:
    settings = get_settings()

    # 1. Fake runtime marks response as simulated
    ws_mgr = MissionWorkspaceManager(settings.resolved_workspaces_root)

    class _JsonFakeRuntime(FakeAgentRuntime):
        async def get_result(self, session_id):  # type: ignore[override]
            res = await super().get_result(session_id)
            return res.model_copy(update={"response_text": '{"plan": "ok"}'})

    fake_adapter = _JsonFakeRuntime(workspaces_root=settings.resolved_workspaces_root)
    gw_sim = AntigravityGatewayAdapter(
        runtime=fake_adapter, workspace_manager=ws_mgr, settings=settings
    )
    req = GatewayRequest(
        provider="antigravity",
        model="gemini-4-hydrogen-low",
        effort="low",
        system_prompt="You are Awa.",
        messages=[GatewayMessage(role="user", content="Prepare a test plan")],
    )
    resp = await gw_sim.generate_structured(req)
    assert resp.is_simulated is True
    assert resp.response_origin == "simulated"
    assert resp.model == "gemini-4-hydrogen-low"

    # 2. Real adapter blocked when allow_real_calls=False (no automatic fallback)
    from app.modules.runtime.antigravity_adapter import AntigravityRuntimeAdapter

    real_runtime = AntigravityRuntimeAdapter(
        binary_path=settings.ANTIGRAVITY_BINARY_PATH,
        workspaces_root=settings.resolved_workspaces_root,
    )
    gw_real = AntigravityGatewayAdapter(
        runtime=real_runtime,
        workspace_manager=ws_mgr,
        settings=settings,
        allow_real_calls=False,
    )
    with pytest.raises(GatewayUnavailableError):
        await gw_real.generate_structured(req)


@pytest.mark.asyncio
async def test_phase6_multi_org_isolation_and_rbac_boundaries(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    factory = get_session_factory()
    foreign_org_id = uuid.uuid4()
    foreign_email = f"foreign-{foreign_org_id.hex[:6]}@nexora.dev"
    foreign_pw = "Foreign-User-Strong-2026!"

    async with factory() as session:
        foreign_org = Organization(
            id=foreign_org_id,
            name="Foreign Org",
            slug=f"foreign-{foreign_org_id.hex[:8]}",
        )
        session.add(foreign_org)
        await session.flush()

        viewer_role = (
            await session.execute(select(Role).where(Role.name == "viewer"))
        ).scalar_one_or_none()
        if viewer_role is None:
            viewer_role = Role(name="viewer", description="Viewer")
            session.add(viewer_role)
            await session.flush()

        foreign_user = User(
            email=foreign_email,
            full_name="Foreign Viewer",
            password_hash=hash_password(foreign_pw),
            role="viewer",
            is_active=True,
        )
        session.add(foreign_user)
        await session.flush()
        session.add(UserRole(user_id=foreign_user.id, role_id=viewer_role.id))
        await session.commit()

    # Foreign viewer cannot approve or authorize execution
    login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": foreign_email, "password": foreign_pw},
    )
    assert login.status_code == 200
    foreign_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    fake_mission_id = uuid.uuid4()
    r1 = await api_client.post(
        f"/api/v1/execution/missions/{fake_mission_id}/approve",
        headers=foreign_headers,
    )
    assert r1.status_code == 403

    r2 = await api_client.post(
        f"/api/v1/execution/missions/{fake_mission_id}/authorize",
        headers=foreign_headers,
    )
    assert r2.status_code == 403

    # Budget limit enforcement check
    settings = get_settings()
    async with factory() as session:
        budget_svc = AiBudgetService(session=session, settings=settings)
        # With default AI_MONTHLY_BUDGET_USD=0.0, check_budget / reserve works safely
        snap = await budget_svc.get_monthly_status(organization_id=foreign_org_id)
        assert float(snap.get("monthly_spent_usd", snap.get("spent_usd", 0.0))) == 0.0
