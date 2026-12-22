from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.models.audit_log import AuditLog
from app.database.models.event import EventRecord
from app.database.models.rbac import Role, UserRole
from app.database.session import close_db_engine, get_session_factory, init_db_engine
from app.main import create_app
from app.repositories.user_repository import UserRepository


async def _login_ceo(client: AsyncClient, env: dict[str, str]) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": env["CEO_EMAIL"], "password": env["CEO_INITIAL_PASSWORD"]},
    )
    assert resp.status_code == 200
    return str(resp.json()["access_token"])


@pytest.mark.asyncio
async def test_awa_conversation_plan_dispatch_and_restart_resilience(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    token = await _login_ceo(api_client, configured_test_env)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create conversation spanning Audiovisual + Social Media + public publish
    create_resp = await api_client.post(
        "/api/v1/conversations",
        headers=headers,
        json={
            "title": "Campagne vidéo produit NEXORA",
            "initial_message": (
                "Préparer une vidéo publicitaire pour NEXORA puis publier une campagne LinkedIn."
            ),
        },
    )
    assert create_resp.status_code == 201
    detail = create_resp.json()
    conv_id = detail["conversation"]["id"]
    assert len(detail["messages"]) == 2
    ceo_msg, awa_msg = detail["messages"][0], detail["messages"][1]
    assert ceo_msg["sender_type"] == "ceo"
    assert awa_msg["sender_type"] == "agent"
    assert awa_msg["structured_payload"]["planner_mode"] == "controlled_simulation"
    assert awa_msg["structured_payload"]["ai_gateway_connected"] is False
    assert set(awa_msg["structured_payload"]["targeted_departments"]) == {
        "audiovisual",
        "social-media",
    }

    # 2. Send a follow-up message keeping context
    follow_resp = await api_client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=headers,
        json={"content": "Cible B2B francophone, priorité élevée."},
    )
    assert follow_resp.status_code == 200
    assert len(follow_resp.json()["messages"]) == 4

    # 3. Dispatch Awa's structured plan into real PostgreSQL missions
    dispatch_resp = await api_client.post(
        f"/api/v1/conversations/{conv_id}/dispatch-plan",
        headers=headers,
        json={"message_id": awa_msg["id"]},
    )
    assert dispatch_resp.status_code == 201
    created_missions = dispatch_resp.json()
    assert len(created_missions) == 2
    av_mission = next(m for m in created_missions if m["department_slug"] == "audiovisual")
    sm_mission = next(m for m in created_missions if m["department_slug"] == "social-media")
    assert av_mission["assigned_agent_slug"] == "fatou"
    assert av_mission["delegated_by_agent_slug"] == "awa"
    assert sm_mission["assigned_agent_slug"] == "aminata"
    assert sm_mission["requires_ceo_approval"] is True
    assert sm_mission["status"] == "awaiting_approval"
    assert av_mission["id"] in sm_mission["depends_on_ids"]

    # Double dispatch must be blocked (409)
    dup_resp = await api_client.post(
        f"/api/v1/conversations/{conv_id}/dispatch-plan",
        headers=headers,
        json={"message_id": awa_msg["id"]},
    )
    assert dup_resp.status_code == 409

    # 4. Simulate API restart: dispose DB engine and instantiate fresh FastAPI app
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh_client:
        history_resp = await fresh_client.get(
            f"/api/v1/conversations/{conv_id}", headers=headers
        )
        assert history_resp.status_code == 200
        restored = history_resp.json()
        assert len(restored["messages"]) == 4
        assert len(restored["missions"]) == 2

        report_resp = await fresh_client.get(
            f"/api/v1/conversations/{conv_id}/report", headers=headers
        )
        assert report_resp.status_code == 200
        report = report_resp.json()
        assert report["total_missions"] == 2
        assert report["counts_by_status"]["awaiting_approval"] == 1


@pytest.mark.asyncio
async def test_mission_lifecycle_dependencies_delegation_and_governance_locks(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    token = await _login_ceo(api_client, configured_test_env)
    headers = {"Authorization": f"Bearer {token}"}

    # Create prerequisite mission A (Development -> Moussa)
    m_a = (
        await api_client.post(
            "/api/v1/missions",
            headers=headers,
            json={
                "title": "Construire API client",
                "objective": "Livrer endpoint REST",
                "original_ceo_request": "Construire une API pour le portail client",
                "department_slug": "development",
                "assigned_agent_slug": "moussa",
                "priority": "high",
                "expected_deliverables": ["OpenAPI spec"],
                "acceptance_criteria": ["Tests verts"],
            },
        )
    ).json()
    assert m_a["status"] == "planned"

    # Create dependent mission B (Opportunities -> Cheikh, awaiting CEO approval, depends on A)
    m_b = (
        await api_client.post(
            "/api/v1/missions",
            headers=headers,
            json={
                "title": "Envoyer campagne démo",
                "objective": "Contacter 10 prospects qualifiés",
                "original_ceo_request": "Envoyer la démo aux prospects",
                "department_slug": "opportunities",
                "assigned_agent_slug": "cheikh",
                "requires_ceo_approval": True,
                "depends_on_mission_ids": [m_a["id"]],
            },
        )
    ).json()
    assert m_b["status"] == "awaiting_approval"

    # Circular dependency check: A cannot depend on B when B depends on A
    cycle_resp = await api_client.post(
        f"/api/v1/missions/{m_a['id']}/dependencies",
        headers=headers,
        json={"depends_on_mission_id": m_b["id"]},
    )
    assert cycle_resp.status_code == 409

    # Forbidden transition: planned -> completed directly must fail
    bad_trans = await api_client.post(
        f"/api/v1/missions/{m_a['id']}/transition",
        headers=headers,
        json={"target_status": "completed"},
    )
    assert bad_trans.status_code == 409

    # Approving B without ceo_approved=True must fail (403)
    unapproved = await api_client.post(
        f"/api/v1/missions/{m_b['id']}/transition",
        headers=headers,
        json={"target_status": "queued", "ceo_approved": False},
    )
    assert unapproved.status_code == 403

    # Approve B -> queued, then try running B before A is completed -> 409 Conflict!
    approved_b = await api_client.post(
        f"/api/v1/missions/{m_b['id']}/transition",
        headers=headers,
        json={"target_status": "queued", "ceo_approved": True, "note": "Validé par CEO"},
    )
    assert approved_b.status_code == 200

    blocked_run = await api_client.post(
        f"/api/v1/missions/{m_b['id']}/transition",
        headers=headers,
        json={"target_status": "running"},
    )
    assert blocked_run.status_code == 409

    # Complete A cleanly: planned -> queued -> running -> review -> completed
    for target, extra in [
        ("queued", {}),
        ("running", {}),
        ("review", {"execution_summary": "API livrée et testée."}),
        (
            "completed",
            {
                "deliverable_refs": [
                    {"label": "Spec OpenAPI", "location": "docs/api/openapi.yaml", "kind": "spec"}
                ]
            },
        ),
    ]:
        step = await api_client.post(
            f"/api/v1/missions/{m_a['id']}/transition",
            headers=headers,
            json={"target_status": target, **extra},
        )
        assert step.status_code == 200

    # Now B can transition to running!
    ok_run_b = await api_client.post(
        f"/api/v1/missions/{m_b['id']}/transition",
        headers=headers,
        json={"target_status": "running"},
    )
    assert ok_run_b.status_code == 200
    assert ok_run_b.json()["mission"]["status"] == "running"

    # Log progress on B
    log_resp = await api_client.post(
        f"/api/v1/missions/{m_b['id']}/logs",
        headers=headers,
        json={"entry_type": "progress", "message": "Brouillons préparés pour 10 prospects."},
    )
    assert log_resp.status_code == 200
    assert any(item["entry_type"] == "progress" for item in log_resp.json()["logs"])

    # Invalid delegations: specialist Phase 2 or mismatched dept/agent must be refused (403)
    bad_spec = await api_client.post(
        f"/api/v1/missions/{m_a['id']}/delegate",
        headers=headers,
        json={"department_slug": "development", "assigned_agent_slug": "software-developer"},
    )
    assert bad_spec.status_code == 403

    bad_mismatch = await api_client.post(
        f"/api/v1/missions/{m_a['id']}/delegate",
        headers=headers,
        json={"department_slug": "development", "assigned_agent_slug": "fatou"},
    )
    assert bad_mismatch.status_code == 403

    # Verify all 18 specialists are still disabled & non-executable
    agents_all = (await api_client.get("/api/v1/agents", headers=headers)).json()
    specialists = [a for a in agents_all if a["phase"] == 2]
    assert len(specialists) == 18
    assert all(s["is_enabled"] is False and s["is_executable"] is False for s in specialists)

    # Verify audit_logs and events recorded Phase 3 operations
    factory = get_session_factory()
    async with factory() as session:
        actions = {row[0] for row in (await session.execute(select(AuditLog.action))).fetchall()}
        ev_types = {row[0] for row in (await session.execute(select(EventRecord.type))).fetchall()}

    expected_actions = {
        "mission.created",
        "mission.status_changed",
        "mission.transition.denied",
        "mission.delegation.denied",
    }
    expected_events = {
        "conversation.message_created",
        "mission.created",
        "mission.status_changed",
        "mission.updated",
    }
    assert expected_actions.issubset(actions)
    assert expected_events.issubset(ev_types)


@pytest.mark.asyncio
async def test_phase3_rbac_permissions_enforced(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as session:
        repo = UserRepository(session)
        member = await repo.get_by_email("viewer-p3@nexora.dev")
        if member is None:
            member = await repo.create(
                email="viewer-p3@nexora.dev",
                full_name="Member P3",
                password_hash=hash_password("Viewer-P3-Password-2026!"),
                role="member",
            )
            member_role = (
                await session.execute(select(Role).where(Role.name == "member"))
            ).scalar_one()
            session.add(UserRole(user_id=member.id, role_id=member_role.id))
            await session.commit()
            await session.refresh(member)

    member_token, _, _ = create_access_token(
        subject=str(member.id),
        email=member.email,
        role=member.role,
        settings=settings,
    )
    headers = {"Authorization": f"Bearer {member_token}"}

    assert (await api_client.get("/api/v1/missions", headers=headers)).status_code == 200
    assert (
        await api_client.post(
            "/api/v1/conversations",
            headers=headers,
            json={"title": "Tentative non autorisée"},
        )
    ).status_code == 403
    assert (
        await api_client.post(
            "/api/v1/missions",
            headers=headers,
            json={
                "title": "Mission interdite",
                "objective": "Test",
                "original_ceo_request": "Test",
                "department_slug": "development",
                "assigned_agent_slug": "moussa",
            },
        )
    ).status_code == 403
