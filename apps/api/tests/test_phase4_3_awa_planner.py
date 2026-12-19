from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.models.agent import Agent
from app.database.models.audit_log import AuditLog
from app.database.models.runtime_session import RuntimeSession
from app.database.models.skill import Skill
from app.database.session import close_db_engine, get_session_factory, init_db_engine
from app.main import create_app
from app.modules.ai_gateway import AntigravityGatewayAdapter, GatewayError
from app.modules.orchestration.awa_planner import AwaIntelligentPlanner
from app.modules.orchestration.llm_planner import LlmGatewayAwaPlanner
from app.modules.orchestration.planner import ApprovedSkillCandidate
from app.modules.runtime.fake_runtime import FakeAgentRuntime
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.modules.skills.importer import compute_directory_sha256
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository


async def _login_ceo(client: AsyncClient, env: dict[str, str]) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": env["CEO_EMAIL"], "password": env["CEO_INITIAL_PASSWORD"]},
    )
    assert resp.status_code == 200
    return str(resp.json()["access_token"])


def _seed_quarantine_dir(
    root: Path, slug: str, content: str
) -> tuple[Path, str, list[dict[str, object]]]:
    skill_dir = root / slug
    skill_dir.mkdir(parents=True, exist_ok=True)
    md = skill_dir / "SKILL.md"
    if md.exists():
        os.chmod(md, 0o644)
    md.write_text(content, encoding="utf-8")
    digest, inv, _has_scripts, _scripts = compute_directory_sha256(
        skill_dir, root_boundary=root
    )
    return skill_dir, digest, inv


@pytest.mark.asyncio
async def test_awa_analyze_valid_ambiguous_incomplete_and_no_approved_skills(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    token = await _login_ceo(api_client, configured_test_env)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Incomplete request -> NEEDS_CLARIFICATION, zero proposed missions, zero auto execution
    incomplete_resp = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={"ceo_request": "Préparer une vidéo"},
    )
    assert incomplete_resp.status_code == 201
    incomplete = incomplete_resp.json()
    assert incomplete["request_assessment"] == "incomplete"
    assert incomplete["status"] == "NEEDS_CLARIFICATION"
    assert incomplete["auto_execution_enabled"] is False
    assert incomplete["tool_permission_policy"] == "strict"
    assert len(incomplete["missing_information"]) >= 1
    assert len(incomplete["clarification_questions"]) >= 1
    assert incomplete["analysis"]["proposed_missions"] == []

    # Incomplete/clarification draft cannot be approved (409)
    bad_approve = await api_client.post(
        f"/api/v1/awa/drafts/{incomplete['id']}/approve",
        headers=headers,
        json={"reason": "Test blocage"},
    )
    assert bad_approve.status_code == 409

    # 2. Ambiguous request -> NEEDS_CLARIFICATION
    ambiguous_resp = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={
            "ceo_request": (
                "Développer le truc du projet comme l'autre fois et peut-être voir tout ça."
            )
        },
    )
    assert ambiguous_resp.status_code == 201
    ambiguous = ambiguous_resp.json()
    assert ambiguous["request_assessment"] == "ambiguous"
    assert ambiguous["status"] == "NEEDS_CLARIFICATION"
    assert len(ambiguous["clarification_questions"]) >= 1
    assert ambiguous["analysis"]["proposed_missions"] == []

    # 3. Valid multi-department request with 0 APPROVED skills in DB -> reports skill_gaps honestly
    valid_resp = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={
            "title": "Plateforme API + Vidéo Lancement",
            "ceo_request": (
                "Concevoir une API REST Python FastAPI sécurisée avec authentification JWT "
                "et tests automatisés, puis produire une vidéo publicitaire B2B et préparer "
                "la campagne LinkedIn de lancement sous contrainte de budget strict."
            ),
        },
    )
    assert valid_resp.status_code == 201
    valid = valid_resp.json()
    assert valid["request_assessment"] == "valid"
    assert valid["status"] == "PENDING_CEO_APPROVAL"
    assert valid["planner_mode"] == "structured_planner"
    assert valid["ai_gateway_connected"] is False
    assert valid["auto_execution_enabled"] is False
    assert valid["tool_permission_policy"] == "strict"
    assert valid["overall_complexity"] in {"high", "critical"}
    assert set(valid["targeted_departments"]) == {"development", "audiovisual", "social-media"}
    assert len(valid["objectives"]) >= 2
    assert len(valid["constraints"]) >= 2
    assert len(valid["deliverables"]) >= 3
    assert len(valid["required_competencies"]) >= 3
    assert valid["selected_approved_skills"] == []
    assert len(valid["skill_gaps"]) >= 1

    # Verify tasks, subtasks, and DAG dependencies
    missions = valid["analysis"]["proposed_missions"]
    assert len(missions) == 3
    dev_m = next(m for m in missions if m["department_slug"] == "development")
    av_m = next(m for m in missions if m["department_slug"] == "audiovisual")
    sm_m = next(m for m in missions if m["department_slug"] == "social-media")
    assert dev_m["ref_index"] in av_m["depends_on_indices"]
    assert av_m["ref_index"] in sm_m["depends_on_indices"]
    assert len(dev_m["subtasks"]) == 2
    assert dev_m["assigned_agent_slug"] == "moussa"

    # Runtime planning blocked cleanly when runtime is disabled / not injected (no silent fallback)
    runtime_denied = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={
            "ceo_request": "Concevoir une API REST Python sécurisée avec tests automatisés.",
            "use_runtime": True,
        },
    )
    assert runtime_denied.status_code == 409


@pytest.mark.asyncio
async def test_awa_exclusive_approved_skills_rbac_persistence_and_no_auto_exec(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    quarantine_root = tmp_path / "quarantine"
    workspaces_root = tmp_path / "workspaces"
    quarantine_root.mkdir(parents=True, exist_ok=True)
    workspaces_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SKILLS_QUARANTINE_ROOT", str(quarantine_root))
    monkeypatch.setenv("NEXORA_WORKSPACES_ROOT", str(workspaces_root))
    get_settings.cache_clear()

    factory = get_session_factory()
    async with factory() as session:
        org_repo = OrganizationRepository(session)
        org = await org_repo.get_organization_by_slug("nexora")
        assert org is not None

        q_api_dir, q_api_sha, q_api_inv = _seed_quarantine_dir(
            quarantine_root,
            "WebDev_API_agy",
            (
                "---\nname: WebDev_API_agy\n"
                "description: REST API FastAPI PostgreSQL JWT\n---\n# API Skill"
            ),
        )
        q_quarantined_dir, q_quar_sha, q_quar_inv = _seed_quarantine_dir(
            quarantine_root,
            "WebDev_Quarantined_agy",
            "---\nname: WebDev_Quarantined_agy\ndescription: API REST secret\n---\n# Quarantined",
        )
        q_rejected_dir, q_rej_sha, q_rej_inv = _seed_quarantine_dir(
            quarantine_root,
            "WebDev_Rejected_agy",
            "---\nname: WebDev_Rejected_agy\ndescription: API REST blocked\n---\n# Rejected",
        )
        q_disabled_dir, q_dis_sha, q_dis_inv = _seed_quarantine_dir(
            quarantine_root,
            "WebDev_Disabled_agy",
            "---\nname: WebDev_Disabled_agy\ndescription: API REST disabled\n---\n# Disabled",
        )
        q_tampered_dir, q_tam_sha, q_tam_inv = _seed_quarantine_dir(
            quarantine_root,
            "WebDev_Tampered_agy",
            "---\nname: WebDev_Tampered_agy\ndescription: API REST tampered\n---\n# Tampered",
        )

        skills_to_seed = [
            Skill(
                organization_id=org.id,
                slug="WebDev_API_agy",
                name="WebDev_API_agy",
                description="REST API FastAPI PostgreSQL JWT",
                domain="development",
                category="Developpement-Web",
                tags=["api", "rest", "fastapi", "jwt"],
                source_group="Skills/Developpement-Web",
                source_relative_path="Skills/Developpement-Web/WebDev_API_agy",
                canonical_source_path=str(q_api_dir),
                quarantine_path=str(q_api_dir),
                file_inventory=q_api_inv,
                sha256_digest=q_api_sha,
                source_modified_detected=False,
                status="APPROVED",
                risk_level="low",
                score_total=92,
            ),
            Skill(
                organization_id=org.id,
                slug="WebDev_Quarantined_agy",
                name="WebDev_Quarantined_agy",
                description="API REST non approuvé",
                domain="development",
                category="Developpement-Web",
                tags=["api", "rest"],
                source_group="Skills/Developpement-Web",
                source_relative_path="Skills/Developpement-Web/WebDev_Quarantined_agy",
                canonical_source_path=str(q_quarantined_dir),
                quarantine_path=str(q_quarantined_dir),
                file_inventory=q_quar_inv,
                sha256_digest=q_quar_sha,
                source_modified_detected=False,
                status="QUARANTINED",
                risk_level="medium",
                score_total=70,
            ),
            Skill(
                organization_id=org.id,
                slug="WebDev_Rejected_agy",
                name="WebDev_Rejected_agy",
                description="API REST rejeté",
                domain="development",
                category="Developpement-Web",
                tags=["api", "rest"],
                source_group="Skills/Developpement-Web",
                source_relative_path="Skills/Developpement-Web/WebDev_Rejected_agy",
                canonical_source_path=str(q_rejected_dir),
                quarantine_path=str(q_rejected_dir),
                file_inventory=q_rej_inv,
                sha256_digest=q_rej_sha,
                source_modified_detected=False,
                status="REJECTED",
                risk_level="high",
                score_total=40,
            ),
            Skill(
                organization_id=org.id,
                slug="WebDev_Disabled_agy",
                name="WebDev_Disabled_agy",
                description="API REST désactivé",
                domain="development",
                category="Developpement-Web",
                tags=["api", "rest"],
                source_group="Skills/Developpement-Web",
                source_relative_path="Skills/Developpement-Web/WebDev_Disabled_agy",
                canonical_source_path=str(q_disabled_dir),
                quarantine_path=str(q_disabled_dir),
                file_inventory=q_dis_inv,
                sha256_digest=q_dis_sha,
                source_modified_detected=False,
                status="DISABLED",
                risk_level="low",
                score_total=85,
            ),
            Skill(
                organization_id=org.id,
                slug="WebDev_Tampered_agy",
                name="WebDev_Tampered_agy",
                description="API REST altéré",
                domain="development",
                category="Developpement-Web",
                tags=["api", "rest"],
                source_group="Skills/Developpement-Web",
                source_relative_path="Skills/Developpement-Web/WebDev_Tampered_agy",
                canonical_source_path=str(q_tampered_dir),
                quarantine_path=str(q_tampered_dir),
                file_inventory=q_tam_inv,
                sha256_digest=q_tam_sha,
                source_modified_detected=True,
                status="APPROVED",
                risk_level="low",
                score_total=95,
            ),
        ]
        for sk in skills_to_seed:
            session.add(sk)

        users = UserRepository(session)
        member = await users.get_by_email("member-awa@nexora.dev")
        if member is None:
            member = await users.create(
                email="member-awa@nexora.dev",
                full_name="Member Viewer",
                password_hash=hash_password("MemberPass-1234!"),
                role="member",
            )
        ai_user = await users.get_by_email("ai-awa@nexora.dev")
        if ai_user is None:
            ai_user = await users.create(
                email="ai-awa@nexora.dev",
                full_name="AI Agent",
                password_hash=hash_password("AgentPass-12345!"),
                role="ai_agent",
            )
        await session.commit()
        await session.refresh(member)
        await session.refresh(ai_user)

        member_token, _, _ = create_access_token(
            subject=str(member.id),
            email=member.email,
            role=member.role,
            settings=get_settings(),
        )
        ai_token, _, _ = create_access_token(
            subject=str(ai_user.id),
            email=ai_user.email,
            role=ai_user.role,
            settings=get_settings(),
        )

        rt_before = (await session.execute(select(RuntimeSession))).scalars().all()
        rt_count_before = len(rt_before)

    ceo_token = await _login_ceo(api_client, configured_test_env)
    ceo_headers = {"Authorization": f"Bearer {ceo_token}"}
    member_headers = {"Authorization": f"Bearer {member_token}"}
    ai_headers = {"Authorization": f"Bearer {ai_token}"}

    # 1. Analyze valid request -> selects ONLY WebDev_API_agy (APPROVED & verified)
    analyze_resp = await api_client.post(
        "/api/v1/awa/analyze",
        headers=ceo_headers,
        json={
            "title": "API REST Client",
            "ceo_request": (
                "Développer une API REST FastAPI sécurisée avec authentification JWT, "
                "PostgreSQL et tests automatisés pour nos clients B2B."
            ),
        },
    )
    assert analyze_resp.status_code == 201
    draft = analyze_resp.json()
    draft_id = draft["id"]
    selected_slugs = [s["slug"] for s in draft["selected_approved_skills"]]
    assert selected_slugs == ["WebDev_API_agy"]

    # 2. Non-CEO users (member & ai_agent) are forbidden to approve or reject drafts
    for non_ceo in (member_headers, ai_headers):
        r_app = await api_client.post(
            f"/api/v1/awa/drafts/{draft_id}/approve",
            headers=non_ceo,
            json={"reason": "Tentative non autorisée"},
        )
        assert r_app.status_code == 403
        r_rej = await api_client.post(
            f"/api/v1/awa/drafts/{draft_id}/reject",
            headers=non_ceo,
            json={"reason": "Tentative refus non autorisée"},
        )
        assert r_rej.status_code == 403

    # 3. Verify persistence across simulated API restart before approval
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh_client:
        fetched = await fresh_client.get(f"/api/v1/awa/drafts/{draft_id}", headers=ceo_headers)
        assert fetched.status_code == 200
        assert fetched.json()["status"] == "PENDING_CEO_APPROVAL"
        assert fetched.json()["selected_approved_skills"][0]["slug"] == "WebDev_API_agy"

        # 4. CEO approves draft -> materializes missions + projects APPROVED skill, zero auto-exec
        approve_resp = await fresh_client.post(
            f"/api/v1/awa/drafts/{draft_id}/approve",
            headers=ceo_headers,
            json={
                "reason": "Plan technique validé par le CEO.",
                "project_skills_to_workspaces": True,
            },
        )
        assert approve_resp.status_code == 200
        approved = approve_resp.json()
        assert approved["auto_execution_triggered"] is False
        assert approved["draft"]["status"] == "APPROVED"
        assert approved["projected_skills_count"] == 1
        created = approved["created_missions"]
        assert len(created) == 3  # 1 parent dev mission + 2 subtasks
        parent_mission = next(m for m in created if m["parent_mission_id"] is None)
        assert parent_mission["status"] in {"planned", "awaiting_approval"}
        assert parent_mission["status"] != "running"
        assert parent_mission["assigned_agent_slug"] == "moussa"
        assert parent_mission["delegated_by_agent_slug"] == "awa"

        # Projected workspace skill exists read-only
        projected_skill_file = (
            workspaces_root
            / parent_mission["id"]
            / ".agents"
            / "skills"
            / "WebDev_API_agy"
            / "SKILL.md"
        )
        assert projected_skill_file.exists()

    # 5. Second draft can be rejected cleanly by CEO with zero missions created
    second_resp = await api_client.post(
        "/api/v1/awa/analyze",
        headers=ceo_headers,
        json={
            "title": "Campagne Réseaux",
            "ceo_request": (
                "Préparer une campagne LinkedIn B2B francophone avec calendrier éditorial."
            ),
        },
    )
    assert second_resp.status_code == 201
    second_id = second_resp.json()["id"]

    reject_resp = await api_client.post(
        f"/api/v1/awa/drafts/{second_id}/reject",
        headers=ceo_headers,
        json={"reason": "Reportée au trimestre prochain."},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["status"] == "REJECTED"
    assert reject_resp.json()["created_mission_ids"] == []

    # 6. Verify 0 new runtime_sessions executed automatically and all 18 specialists still disabled
    async with get_session_factory()() as session:
        rt_rows_after = (await session.execute(select(RuntimeSession))).scalars().all()
        assert len(rt_rows_after) == rt_count_before
        created_uuids = [uuid.UUID(m["id"]) for m in created]
        mission_rt_rows = (
            await session.execute(
                select(RuntimeSession).where(RuntimeSession.mission_id.in_(created_uuids))
            )
        ).scalars().all()
        assert mission_rt_rows == []

        specialists = (
            await session.execute(select(Agent).where(Agent.phase == 2))
        ).scalars().all()
        assert len(specialists) == 18
        assert all(not a.is_enabled and not a.is_executable for a in specialists)

        denied_audits = (
            await session.execute(
                select(AuditLog).where(AuditLog.action == "auth.permission.denied")
            )
        ).scalars().all()
        assert len(denied_audits) >= 2


@pytest.mark.asyncio
async def test_antigravity_awa_planner_sandbox_strict_and_skill_filtering(
    tmp_path: Path,
) -> None:
    ws_manager = MissionWorkspaceManager(tmp_path / "workspaces")
    fake_rt = FakeAgentRuntime(workspaces_root=tmp_path / "workspaces")

    # Guard: non-simulated runtime forbidden when allow_real_runtime=False.
    planner = LlmGatewayAwaPlanner(
        gateway=AntigravityGatewayAdapter(
            runtime=fake_rt, workspace_manager=ws_manager, allow_real_calls=False
        ),
        provider="antigravity",
        model="gemini-4-hydrogen-low",
        retry_attempts=0,
    )

    # FakeAgentRuntime returns no structured output -> blocked cleanly (no fake success)
    with pytest.raises(GatewayError):
        await planner.analyze_request(ceo_message="Créer une API Python sécurisée.")

    # Inject controlled FakeAgentRuntime returning structured schema JSON with an unauthorized slug
    class _StructuredFakeRuntime(FakeAgentRuntime):
        async def run(self, request):  # type: ignore[override]
            assert request.sandbox_enabled is True
            assert request.tool_permission == "strict"
            assert request.disable_slash_commands is True
            res = await super().run(request)
            return res.model_copy(
                update={
                    "structured_output": {
                        "request_assessment": "valid",
                        "confidence_score": 0.91,
                        "detected_intent": "awa_plan:development",
                        "summary_reply": "Plan runtime validé.",
                        "targeted_departments": ["development"],
                        "objectives": ["Livrer API REST sécurisée"],
                        "constraints": ["toolPermission=strict"],
                        "deliverables": ["API REST + tests"],
                        "missing_information": [],
                        "clarification_questions": [],
                        "sensitive_actions_detected": [],
                        "required_competencies": ["backend_api"],
                        "selected_skill_slugs": ["WebDev_API_agy", "Evil_Unapproved_agy"],
                        "overall_complexity": "medium",
                        "proposed_missions": [
                            {
                                "ref_index": 0,
                                "title": "API REST sécurisée — Moussa",
                                "description": "Construire API",
                                "objective": "API sécurisée",
                                "department_slug": "development",
                                "assigned_agent_slug": "moussa",
                                "priority": "high",
                                "expected_result": "Tests verts",
                                "expected_deliverables": ["API"],
                                "acceptance_criteria": ["Pytest OK"],
                                "requires_ceo_approval": False,
                                "depends_on_indices": [],
                                "subtasks": [],
                            }
                        ],
                    }
                }
            )

    import uuid as _uuid

    approved_only = [
        ApprovedSkillCandidate(
            skill_id=_uuid.uuid4(),
            slug="WebDev_API_agy",
            name="WebDev_API_agy",
            domain="development",
            score_total=90,
            sha256_digest="abc123",
            status="APPROVED",
            source_modified_detected=False,
        )
    ]
    rt_planner = LlmGatewayAwaPlanner(
        gateway=AntigravityGatewayAdapter(
            runtime=_StructuredFakeRuntime(workspaces_root=tmp_path / "workspaces"),
            workspace_manager=ws_manager,
            allow_real_calls=False,
        ),
        provider="antigravity",
        model="gemini-4-hydrogen-low",
        retry_attempts=0,
    )
    out = await rt_planner.analyze_request(
        ceo_message="Créer une API REST sécurisée",
        approved_skills=approved_only,
    )
    assert out.planner_mode == "antigravity_llm"
    assert out.ai_gateway_connected is False  # Fake runtime is honestly marked non-real
    assert out.tool_permission_policy == "strict"
    assert out.auto_execution_enabled is False
    # Unapproved slug was stripped by backend governance
    assert [s.slug for s in out.selected_approved_skills] == ["WebDev_API_agy"]

    # Also test local AwaIntelligentPlanner directly excludes non-APPROVED skills
    local_out = await AwaIntelligentPlanner().analyze_request(
        ceo_message="Créer une API REST Python sécurisée avec tests automatisés.",
        approved_skills=[
            *approved_only,
            ApprovedSkillCandidate(
                skill_id=_uuid.uuid4(),
                slug="NotApproved_agy",
                name="NotApproved_agy",
                domain="development",
                score_total=100,
                sha256_digest="xyz",
                status="PENDING_REVIEW",
                source_modified_detected=False,
            ),
        ],
    )
    assert [s.slug for s in local_out.selected_approved_skills] == ["WebDev_API_agy"]
