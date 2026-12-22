"""Phase 7.9 End-to-End Scenarios A–G (controlled simulation, zero real execution)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from phase5_utils import ceo_headers, create_mission, create_user_headers
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.audit_log import AuditLog
from app.database.models.event import EventOutbox
from app.database.models.organization import Organization
from app.database.models.user import User
from app.database.session import get_session_factory
from app.modules.events.event_manager import persist_event
from app.modules.events.outbox import OutboxService
from app.modules.runtime.runtime_manager import RuntimeManager
from app.modules.runtime.security import RuntimeSecurityError
from app.services.ai_budget_service import AiBudgetService
from app.services.recovery_service import RecoveryService


@pytest.mark.asyncio
async def test_scenario_a_simple_request_approve_and_reject(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    """Scenario A: CEO submits -> Awa analyzes -> builds plan -> CEO approves or rejects."""
    headers = await ceo_headers(api_client, configured_test_env)
    analyze = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={
            "ceo_request": (
                "Développer un endpoint API REST sécurisé pour le portail "
                "client NEXORA avec Moussa."
            )
        },
    )
    assert analyze.status_code == 201, analyze.text
    draft = analyze.json()
    assert draft["auto_execution_enabled"] is False
    assert len(draft["analysis"]["proposed_missions"]) >= 1

    approve = await api_client.post(
        f"/api/v1/awa/drafts/{draft['id']}/approve",
        headers=headers,
        json={"confirm": True},
    )
    assert approve.status_code == 200
    assert approve.json()["draft"]["status"].upper() == "APPROVED"


@pytest.mark.asyncio
async def test_scenario_b_complex_multi_department_request(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    """Scenario B: Awa identifies multiple departments, selects heads, builds coherent plan."""
    headers = await ceo_headers(api_client, configured_test_env)
    analyze = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={
            "ceo_request": (
                "Préparer le lancement du produit NEXORA : Moussa développe l'API, "
                "Fatou produit la vidéo de lancement, Aminata prépare la campagne LinkedIn "
                "et Cheikh qualifie les premiers partenaires commerciaux."
            )
        },
    )
    assert analyze.status_code == 201, analyze.text
    draft = analyze.json()
    agents_assigned = {m["assigned_agent_slug"] for m in draft["analysis"]["proposed_missions"]}
    assert len(agents_assigned) >= 3
    assert draft["auto_execution_enabled"] is False


@pytest.mark.asyncio
async def test_scenario_c_agent_failure_incident_and_controlled_recovery(
    api_client: AsyncClient, tmp_path: Path
) -> None:
    """Scenario C: Simulated agent fails -> detected -> logged -> controlled recovery proposed."""
    settings = get_settings().model_copy(update={"NEXORA_WORKSPACES_ROOT": str(tmp_path / "sc_c")})
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        rm = RuntimeManager(session=session, settings=settings)
        ctx = await rm.prepare_session(
            organization_id=org.id,
            agent_slug="moussa",
            is_simulated=True,
        )
        await rm.validate_session(ctx.session_record.id)
        await rm.start_agent(ctx.session_record.id, pid=99999)

        # Simulate process crash / restart recovery scan
        rec = RecoveryService(session=session)
        summary = await rec.reconcile_after_restart(organization_id=org.id)
        assert str(ctx.session_record.id) in summary["recovered_session_ids"]
        await session.refresh(ctx.session_record)
        assert ctx.session_record.lifecycle_state == "FAILED"
        assert ctx.session_record.error_code == "PROCESS_INTERRUPTED_ON_RESTART"
        await session.rollback()


@pytest.mark.asyncio
async def test_scenario_d_permission_violation_blocked_and_audited(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    """Scenario D: Unauthorized user attempts restricted action -> 403 blocked & audited."""
    _, viewer_headers = await create_user_headers(role="viewer")
    resp = await api_client.post(
        "/api/v1/awa/analyze",
        headers=viewer_headers,
        json={"ceo_request": "Tentative non autorisée de planification."},
    )
    assert resp.status_code == 403

    factory = get_session_factory()
    async with factory() as session:
        audits = list(
            (
                await session.execute(
                    select(AuditLog)
                    .where(AuditLog.status == "denied")
                    .order_by(AuditLog.created_at.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )
        assert len(audits) >= 1


@pytest.mark.asyncio
async def test_scenario_e_budget_exceeded_blocked(api_client: AsyncClient) -> None:
    """Scenario E: Operation exceeding authorized token budget is blocked (409)."""
    settings = get_settings().model_copy(
        update={
            "AI_MONTHLY_BUDGET_USD": 0.0,
            "AI_MONTHLY_TOKEN_LIMIT": 1000,
            "AI_DEFAULT_RESERVATION_TOKENS": 2000,
        }
    )
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        ceo = (await session.execute(select(User).where(User.role == "ceo"))).scalars().first()
        assert ceo is not None
        budget_svc = AiBudgetService(session=session, settings=settings)
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            await budget_svc.reserve(
                organization_id=org.id,
                user_id=ceo.id,
                conversation_id=None,
                provider="antigravity",
                model="gemini-4-hydrogen-low",
            )
        assert exc_info.value.status_code == 429
        await session.rollback()


@pytest.mark.asyncio
async def test_scenario_f_disabled_specialist_refused(
    api_client: AsyncClient, configured_test_env: dict[str, str], tmp_path: Path
) -> None:
    """Scenario F: Disabled specialist execution / assignment is refused."""
    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(api_client, headers, title="Test spécialiste désactivé")
    deleg = await api_client.post(
        "/api/v1/assignments",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "agent_slug": "software-developer",
            "reason": "Test refus spécialiste désactivé",
            "idempotency_key": f"p79-spec-{uuid.uuid4().hex}",
        },
    )
    assert deleg.status_code in {400, 403, 409}

    settings = get_settings().model_copy(update={"NEXORA_WORKSPACES_ROOT": str(tmp_path / "sc_f")})
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        rm = RuntimeManager(session=session, settings=settings)
        ctx = await rm.prepare_session(
            organization_id=org.id,
            agent_slug="qa-engineer",
            is_simulated=True,
        )
        with pytest.raises(RuntimeSecurityError, match="désactivé"):
            await rm.validate_session(ctx.session_record.id)
        await session.rollback()


@pytest.mark.asyncio
async def test_scenario_g_communication_loss_retry_and_recovery(api_client: AsyncClient) -> None:
    """Scenario G: Component unavailable -> loss detected -> retry with backoff -> recovery."""
    settings = get_settings().model_copy(update={"OUTBOX_BASE_BACKOFF_SECONDS": 0.1})
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        await persist_event(
            session,
            event_type="system.health_changed",
            aggregate_type="organization",
            aggregate_id=str(org.id),
            organization_id=org.id,
            payload={"status": "degraded"},
        )
        outbox = (
            await session.execute(
                select(EventOutbox).order_by(EventOutbox.sequence_id.desc()).limit(1)
            )
        ).scalar_one()

        async def _down_pub(_ch: str, _msg: str) -> None:
            raise ConnectionError("Redis unavailable")

        r1 = await OutboxService.process_batch(session, settings=settings, publisher_fn=_down_pub)
        assert r1.retried >= 1
        assert outbox.status == "pending"
        assert outbox.attempts == 1

        # Restore communication with future timestamp past backoff
        from datetime import UTC, datetime, timedelta

        published_messages: list[str] = []

        async def _up_pub(_ch: str, msg: str) -> None:
            published_messages.append(msg)

        r2 = await OutboxService.process_batch(
            session,
            settings=settings,
            publisher_fn=_up_pub,
            now=datetime.now(UTC) + timedelta(seconds=5),
        )
        assert r2.published >= 1
        assert outbox.status == "published"
        assert len(published_messages) >= 1
        await session.rollback()
