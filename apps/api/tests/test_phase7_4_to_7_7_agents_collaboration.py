"""Phase 7.4–7.7 tests: Awa Planner, 5 Heads, 18 Specialists, & Collaboration."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from phase5_utils import ceo_headers, create_mission
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.agent import Agent
from app.database.models.organization import Organization
from app.database.session import get_session_factory
from app.modules.orchestration.planner import ControlledCoordinatorPlanner
from app.modules.runtime.runtime_manager import RuntimeManager
from app.modules.runtime.security import RuntimeSecurityError

REPO_ROOT = Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# 7.4 — Awa Intelligent Validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase7_4_awa_planner_scenarios_simple_complex_ambiguous_risk() -> None:
    planner = ControlledCoordinatorPlanner()

    # 1. Simple request
    simple = await planner.analyze_request(
        ceo_message="Développer un endpoint API REST sécurisé pour l'authentification.",
    )
    assert simple.proposed_missions
    assert simple.auto_execution_enabled is False
    assert any(m.assigned_agent_slug == "moussa" for m in simple.proposed_missions)
    assert all(m.expected_deliverables for m in simple.proposed_missions)

    # 2. Complex multi-department request
    complex_res = await planner.analyze_request(
        ceo_message=(
            "Lancer la nouvelle offre SaaS NEXORA : développer le portail API web avec Moussa, "
            "produire une vidéo de lancement YouTube avec Fatou, lancer la campagne LinkedIn "
            "avec Aminata et prospecter les partenaires avec Cheikh."
        ),
    )
    assigned_leads = {m.assigned_agent_slug for m in complex_res.proposed_missions}
    assert len(assigned_leads) >= 3
    assert complex_res.auto_execution_enabled is False

    # 3. Ambiguous / short request -> missing information / clarification
    ambiguous = await planner.analyze_request(
        ceo_message="Fais quelque chose",
    )
    assert (
        ambiguous.request_assessment in {"ambiguous", "incomplete"}
        or len(ambiguous.clarification_questions) >= 1
        or len(ambiguous.missing_information) >= 1
    )

    # 4. Security-risk / irreversible request -> requires CEO approval
    risky = await planner.analyze_request(
        ceo_message=(
            "Déployer en production et supprimer les anciens secrets puis publier sur LinkedIn."
        ),
    )
    assert risky.auto_execution_enabled is False
    assert any(m.requires_ceo_approval for m in risky.proposed_missions) or bool(
        risky.sensitive_actions_detected
    )


@pytest.mark.asyncio
async def test_phase7_4_awa_conversation_persistence_and_ceo_plan_approval(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)

    # 1. Create an Awa planning conversation and verify persistence
    conv_resp = await api_client.post(
        "/api/v1/awa/conversations",
        headers=headers,
        json={"title": "Audit sécurité API Phase 7.4"},
    )
    assert conv_resp.status_code == 201, conv_resp.text
    conv_id = conv_resp.json()["conversation"]["id"]

    conv_detail = await api_client.get(
        f"/api/v1/awa/conversations/{conv_id}",
        headers=headers,
    )
    assert conv_detail.status_code == 200

    # 2. Analyze & create first draft, then reject it
    analyze_1 = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={
            "ceo_request": "Préparer un plan technique pour auditer la sécurité de l'API NEXORA.",
        },
    )
    assert analyze_1.status_code == 201, analyze_1.text
    draft_1 = analyze_1.json()
    assert draft_1["auto_execution_enabled"] is False

    rej = await api_client.post(
        f"/api/v1/awa/drafts/{draft_1['id']}/reject",
        headers=headers,
        json={"reason": "Ajuster le périmètre avant approbation."},
    )
    assert rej.status_code == 200, rej.text
    assert rej.json()["status"].upper() == "REJECTED"

    analyze_2 = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={
            "ceo_request": "Construis le plan d'audit API avec Moussa et vérifie les endpoints.",
        },
    )
    assert analyze_2.status_code == 201, analyze_2.text
    draft_2 = analyze_2.json()

    app_resp = await api_client.post(
        f"/api/v1/awa/drafts/{draft_2['id']}/approve",
        headers=headers,
        json={"confirm": True},
    )
    assert app_resp.status_code == 200, app_resp.text
    assert app_resp.json()["draft"]["status"].upper() == "APPROVED"


# ---------------------------------------------------------------------------
# 7.5 — Validation of the 5 Heads (Awa, Moussa, Fatou, Aminata, Cheikh)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase7_5_validate_five_heads_identity_governance_and_limits(
    api_client: AsyncClient,
) -> None:
    roster = json.loads((REPO_ROOT / "agents" / "roster.json").read_text(encoding="utf-8"))
    leads_roster = {item["id"]: item for item in roster["phase_1_active_leads"]}
    assert set(leads_roster.keys()) == {"awa", "moussa", "fatou", "aminata", "cheikh"}

    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        agents = list(
            (
                await session.execute(
                    select(Agent).where(
                        Agent.organization_id == org.id,
                        Agent.slug.in_(["awa", "moussa", "fatou", "aminata", "cheikh"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        by_slug = {a.slug: a for a in agents}
        assert set(by_slug.keys()) == {"awa", "moussa", "fatou", "aminata", "cheikh"}

        for slug, agent in by_slug.items():
            assert agent.is_enabled is True
            assert agent.is_executable is False, f"{slug} must remain non-executable"
            assert agent.mission, f"{slug} missing mission"
            assert len(agent.exclusions or []) >= 1, f"{slug} missing governance exclusions"
            yaml_path = REPO_ROOT / leads_roster[slug]["config_file"]
            assert yaml_path.exists(), f"Missing YAML for {slug}"


# ---------------------------------------------------------------------------
# 7.6 — Validation of the 18 Specialists
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase7_6_validate_eighteen_specialists_disabled_and_blocked(
    api_client: AsyncClient, tmp_path: Path
) -> None:
    roster = json.loads((REPO_ROOT / "agents" / "roster.json").read_text(encoding="utf-8"))
    spec_roster = roster["phase_2_planned_specialists"]
    assert len(spec_roster) == 18

    spec_slugs = {s["id"] for s in spec_roster}
    factory = get_session_factory()
    settings = get_settings().model_copy(
        update={"NEXORA_WORKSPACES_ROOT": str(tmp_path / "spec_ws")}
    )

    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        db_specs = list(
            (
                await session.execute(
                    select(Agent).where(
                        Agent.organization_id == org.id,
                        Agent.slug.in_(list(spec_slugs)),
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(db_specs) == 18
        for sp in db_specs:
            assert sp.is_enabled is False
            assert sp.is_executable is False

        rm = RuntimeManager(session=session, settings=settings)
        ctx = await rm.prepare_session(
            organization_id=org.id,
            agent_slug="software-developer",
            is_simulated=True,
        )
        with pytest.raises(RuntimeSecurityError, match="désactivé"):
            await rm.validate_session(ctx.session_record.id)
        await session.rollback()


# ---------------------------------------------------------------------------
# 7.7 — Real Collaboration Mechanisms (Simulated Agents)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase7_7_inter_agent_communication_delegation_collaboration_supervision(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(api_client, headers, title="Collaboration Phase 7.7")

    # 1. Inter-agent message Awa -> Moussa
    msg_resp = await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "sender_agent_slug": "awa",
            "recipient_agent_slug": "moussa",
            "message_type": "INFORMATION_REQUEST",
            "content": "Préparer les spécifications techniques pour le module Phase 7.",
            "structured_payload": {"subject": "Brief technique", "priority": "normal"},
            "idempotency_key": f"p77-msg-{uuid.uuid4().hex}",
        },
    )
    assert msg_resp.status_code == 201, msg_resp.text
    assert msg_resp.json()["recipient_agent_slug"] == "moussa"

    # 2. Collaboration request Moussa -> Fatou
    collab_resp = await api_client.post(
        "/api/v1/collaborations",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "requester_agent_slug": "moussa",
            "target_agent_slug": "fatou",
            "collaboration_type": "ASSET_PRODUCTION",
            "scope": "Produire les visuels de démonstration pour la documentation.",
            "expected_deliverable": "Pack visuel PNG/WebM",
            "idempotency_key": f"p77-col-{uuid.uuid4().hex}",
        },
    )
    assert collab_resp.status_code == 201, collab_resp.text
    assert collab_resp.json()["status"] == "PENDING"

    # 3. Supervision overview reflects live missions & agents
    sup_resp = await api_client.get("/api/v1/supervision/overview", headers=headers)
    assert sup_resp.status_code == 200, sup_resp.text
    assert sup_resp.json()["missions_total"] >= 1
