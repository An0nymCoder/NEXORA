"""Phase 10 readiness tests: progressive collaboration, Awa protocol, and Virtual HQ."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from phase5_utils import ceo_headers, create_mission, create_user_headers
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.organization import Organization
from app.database.session import get_session_factory
from app.modules.orchestration.planner import ControlledCoordinatorPlanner
from app.modules.runtime.runtime_manager import RuntimeManager
from app.modules.runtime.security import RuntimeSecurityError

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_phase10_staging_configs_exist_and_keep_locks() -> None:
    compose_staging = REPO_ROOT / "infrastructure" / "docker" / "docker-compose.staging.yml"
    env_staging = REPO_ROOT / ".env.staging.example"
    assert compose_staging.exists()
    assert env_staging.exists()

    env_text = env_staging.read_text(encoding="utf-8")
    assert "ANTIGRAVITY_PLANNING_ENABLED=false" in env_text
    assert "ANTIGRAVITY_RUNTIME_ENABLED=false" in env_text
    assert "SKILLS_ALLOW_SCRIPT_EXECUTION=False" in env_text
    assert "AWA_PLANNER_PROVIDER=antigravity" in env_text
    assert "AWA_PLANNER_MODEL=gemini-4-hydrogen-low" in env_text
    assert "AWA_PLANNER_EFFORT=low" in env_text


@pytest.mark.asyncio
async def test_phase10_7_progressive_collaboration_waves_and_virtual_hq_distinction(
    api_client: AsyncClient, configured_test_env: dict[str, str], tmp_path: Path
) -> None:
    """Validate progressive collaboration 1..5 and Virtual HQ simulated/executable flags."""
    headers = await ceo_headers(api_client, configured_test_env)
    planner = ControlledCoordinatorPlanner()

    # 1. Awa alone (generic coordination)
    awa_only = await planner.analyze_request(
        ceo_message="Préparer le briefing hebdomadaire interne pour NEXORA."
    )
    assert awa_only.auto_execution_enabled is False
    assert awa_only.proposed_missions[0].assigned_agent_slug == "awa"

    # 2. Awa + 1 head (Moussa)
    awa_moussa = await planner.analyze_request(
        ceo_message="Développer une API sécurisée pour le portail client NEXORA."
    )
    assert any(m.assigned_agent_slug == "moussa" for m in awa_moussa.proposed_missions)

    # 3. Awa + multiple heads & 4. cross-department collaboration
    multi = await planner.analyze_request(
        ceo_message=(
            "Créer l'application web NEXORA, produire la vidéo YouTube de lancement, "
            "lancer la campagne LinkedIn et qualifier les premiers partenaires commerciaux."
        )
    )
    assert len({m.assigned_agent_slug for m in multi.proposed_missions}) >= 3

    # 5. Specialist execution blocked
    settings = get_settings().model_copy(update={"NEXORA_WORKSPACES_ROOT": str(tmp_path / "p10")})
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        rm = RuntimeManager(session=session, settings=settings)
        ctx = await rm.prepare_session(
            organization_id=org.id,
            agent_slug="software-developer",
            is_simulated=True,
        )
        with pytest.raises(RuntimeSecurityError, match="désactivé"):
            await rm.validate_session(ctx.session_record.id)
        await session.rollback()

    # Inter-agent collaboration + Virtual HQ distinction (is_executable=False)
    mission = await create_mission(api_client, headers, title="Phase 10 Collaboration")
    msg_resp = await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "sender_agent_slug": "awa",
            "recipient_agent_slug": "aminata",
            "message_type": "INFORMATION_REQUEST",
            "content": "Vérifier l'architecture avant préparation Phase 10.",
            "structured_payload": {"subject": "Phase 10", "priority": "normal"},
            "idempotency_key": f"p10-msg-{uuid.uuid4().hex}",
        },
    )
    assert msg_resp.status_code == 201

    vhq = await api_client.get("/api/v1/virtual-office/overview", headers=headers)
    assert vhq.status_code == 200
    agents = vhq.json()["agents"]
    assert len(agents) == 23
    assert all(a["is_executable"] is False for a in agents)

    # Non-CEO cannot approve governance / Awa plans
    _, viewer_headers = await create_user_headers(role="viewer")
    denied = await api_client.post(
        "/api/v1/awa/analyze",
        headers=viewer_headers,
        json={"ceo_request": "Test gouvernance Phase 10"},
    )
    assert denied.status_code == 403
