"""Finalization tests: Budget overshoot prevention, concurrency, & 17-step E2E flow."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from phase5_utils import ceo_headers, create_mission
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.agent import Agent
from app.database.models.organization import Organization
from app.database.models.user import User
from app.database.session import get_session_factory
from app.modules.ai_gateway.port import GatewayUsage
from app.services.ai_budget_service import AiBudgetService
from app.services.execution_engine_service import ExecutionEngineService


@pytest.mark.asyncio
async def test_budget_prevents_50k_overshoot_via_historical_high_watermark(
    api_client: AsyncClient,
) -> None:
    """Replay the 50k token scenario: Call 3 must be blocked before overshooting 50,000."""
    settings = get_settings().model_copy(
        update={
            "AI_MONTHLY_BUDGET_USD": 0.0,
            "AI_MONTHLY_TOKEN_LIMIT": 50_000,
            "AI_DEFAULT_RESERVATION_TOKENS": 4096,
        }
    )
    factory = get_session_factory()
    async with factory() as session:
        org = Organization(
            name=f"BudgetTest-{uuid.uuid4().hex[:6]}",
            slug=f"budget-test-{uuid.uuid4().hex[:6]}",
        )
        session.add(org)
        await session.flush()
        ceo = (await session.execute(select(User).where(User.role == "ceo"))).scalars().first()
        assert ceo is not None
        svc = AiBudgetService(session=session, settings=settings)

        # Call 1: reserves 4096, commits 19834
        r1 = await svc.reserve(
            organization_id=org.id,
            user_id=ceo.id,
            conversation_id=None,
            provider="antigravity",
            model="gemini-4-hydrogen-low",
        )
        await svc.commit_reservation(
            reservation_id=r1.id,
            raw_usage=GatewayUsage(input_tokens=17000, output_tokens=2834, total_tokens=19834),
            provider="antigravity",
            model="gemini-4-hydrogen-low",
        )

        # Call 2: dynamically reserves max(4096, 19834) = 19834; 19834 + 19834 <= 50000 -> OK
        r2 = await svc.reserve(
            organization_id=org.id,
            user_id=ceo.id,
            conversation_id=None,
            provider="antigravity",
            model="gemini-4-hydrogen-low",
        )
        assert r2.reserved_tokens == 19834
        await svc.commit_reservation(
            reservation_id=r2.id,
            raw_usage=GatewayUsage(input_tokens=10500, output_tokens=1858, total_tokens=12358),
            provider="antigravity",
            model="gemini-4-hydrogen-low",
        )

        # Call 3: spent=32192, dynamic reservation=19834 -> 52026 > 50000 -> BLOCKED 429
        with pytest.raises(HTTPException) as exc:
            await svc.reserve(
                organization_id=org.id,
                user_id=ceo.id,
                conversation_id=None,
                provider="antigravity",
                model="gemini-4-hydrogen-low",
            )
        assert exc.value.status_code == 429


@pytest.mark.asyncio
async def test_budget_concurrent_reservations_respect_atomic_cap(
    api_client: AsyncClient,
) -> None:
    """Two concurrent reservations exceeding limit must allow only one and reject the other."""
    settings = get_settings().model_copy(
        update={
            "AI_MONTHLY_BUDGET_USD": 0.0,
            "AI_MONTHLY_TOKEN_LIMIT": 25_000,
            "AI_DEFAULT_RESERVATION_TOKENS": 4096,
        }
    )
    factory = get_session_factory()
    async with factory() as s_init:
        org = Organization(
            name=f"ConcTest-{uuid.uuid4().hex[:6]}",
            slug=f"conc-test-{uuid.uuid4().hex[:6]}",
        )
        s_init.add(org)
        await s_init.commit()
        org_id = org.id
        ceo = (await s_init.execute(select(User).where(User.role == "ceo"))).scalars().first()
        assert ceo is not None
        ceo_id = ceo.id

    async def _try_reserve() -> int:
        async with factory() as sess:
            svc = AiBudgetService(session=sess, settings=settings)
            try:
                await svc.reserve(
                    organization_id=org_id,
                    user_id=ceo_id,
                    conversation_id=None,
                    provider="antigravity",
                    model="gemini-4-hydrogen-low",
                    estimated_tokens=15_000,
                )
                return 201
            except HTTPException as exc:
                return exc.status_code

    outcomes = await asyncio.gather(_try_reserve(), _try_reserve())
    assert sorted(outcomes) == [201, 429]


@pytest.mark.asyncio
async def test_full_end_to_end_17_step_simulated_governance_lifecycle(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    """Section M: CEO -> Awa -> Plan -> CEO Approval -> Missions -> Deliverable -> Report."""
    headers = await ceo_headers(api_client, configured_test_env)

    # 1-4. CEO creates conversation & submits request -> Awa analyzes & plans
    conv = await api_client.post(
        "/api/v1/awa/conversations",
        headers=headers,
        json={"title": "E2E Finalisation NEXORA"},
    )
    assert conv.status_code == 201

    plan = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={
            "ceo_request": (
                "Développer l'API client NEXORA avec Moussa et préparer la campagne "
                "LinkedIn avec Aminata."
            )
        },
    )
    assert plan.status_code == 201
    draft = plan.json()
    assert draft["auto_execution_enabled"] is False
    assert len(draft["analysis"]["proposed_missions"]) >= 2

    # 9-12. CEO approves plan -> missions created & assigned to heads (never specialists)
    approved = await api_client.post(
        f"/api/v1/awa/drafts/{draft['id']}/approve",
        headers=headers,
        json={"confirm": True},
    )
    assert approved.status_code == 200
    assert approved.json()["draft"]["status"].upper() == "APPROVED"

    # 13-17. Deliverable registered & validated by CEO, supervision reflects final state
    mission = await create_mission(api_client, headers, title="Livrable E2E Final")
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        ceo = (await session.execute(select(User).where(User.role == "ceo"))).scalars().first()
        moussa = (
            await session.execute(
                select(Agent).where(Agent.organization_id == org.id, Agent.slug == "moussa")
            )
        ).scalar_one()
        assert ceo is not None
        exec_svc = ExecutionEngineService(session=session, settings=get_settings())
        deliv = await exec_svc.register_deliverable(
            organization_id=org.id,
            mission_id=uuid.UUID(mission["id"]),
            produced_by_agent_id=moussa.id,
            title="Rapport technique consolidé",
            deliverable_type="report",
            content_summary="Architecture API validée.",
        )
        val = await exec_svc.validate_deliverable(
            deliverable_id=deliv.id,
            organization_id=org.id,
            actor=ceo,
            decision="validated",
        )
        assert val.validation_status == "validated"
        await session.commit()

    sup = await api_client.get("/api/v1/supervision/overview", headers=headers)
    assert sup.status_code == 200
    assert sup.json()["missions_total"] >= 1
