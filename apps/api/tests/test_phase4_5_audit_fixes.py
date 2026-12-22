"""Phase 4.5 post-audit regression suite (AUD-01 .. AUD-06).

No test here invokes a real LLM provider or `agy`: every gateway is a local fake and
budget tests run against the isolated `nexora_test` PostgreSQL database.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import func, select

from app.api.v1.endpoints.awa import get_awa_llm_gateway
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.models.agent import Agent
from app.database.models.ai_budget import AiBudgetAccount, AiBudgetReservation
from app.database.models.conversation import Conversation
from app.database.models.mission import Mission, MissionDependency
from app.database.models.organization import Organization
from app.database.models.plan_draft import AwaPlanDraft
from app.database.models.rbac import Role, UserRole
from app.database.models.runtime_session import RuntimeSession
from app.database.models.user import User
from app.database.session import get_session_factory
from app.modules.ai_gateway import (
    GatewayNetworkError,
    GatewayRequest,
    GatewayResponse,
    GatewayTimeoutError,
    GatewayUsage,
    LlmGatewayPort,
)
from app.modules.ai_gateway.pricing import resolve_usage_cost
from app.modules.orchestration.awa_planner import _validate_plan_dag, topological_order_drafts
from app.modules.orchestration.planner import AwaAnalysisResult, PlannedMissionDraft
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.awa import AwaConversationMessageRequest
from app.services.ai_budget_service import AiBudgetService
from app.services.awa_planning_service import AwaPlanningService

# --------------------------------------------------------------------------- helpers


def _draft(
    ref: int,
    *,
    deps: list[int] | None = None,
    mission_deps: list[int] | None = None,
    subs: list[PlannedMissionDraft] | None = None,
    dept: str = "development",
    agent: str = "moussa",
    title: str | None = None,
) -> PlannedMissionDraft:
    return PlannedMissionDraft(
        ref_index=ref,
        title=title or f"Mission test {ref}",
        description="Description de test",
        objective="Objectif de test",
        department_slug=dept,  # type: ignore[arg-type]
        assigned_agent_slug=agent,  # type: ignore[arg-type]
        expected_result="Résultat attendu",
        expected_deliverables=["x"],
        acceptance_criteria=["ok"],
        depends_on_indices=deps or [],
        depends_on_mission_indices=mission_deps or [],
        subtasks=subs or [],
    )


async def _login_ceo(client: AsyncClient, env: dict[str, str]) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": env["CEO_EMAIL"], "password": env["CEO_INITIAL_PASSWORD"]},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _count(session: Any, model: Any) -> int:
    return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


async def _new_org() -> uuid.UUID:
    async with get_session_factory()() as session:
        org = Organization(slug=f"org-{uuid.uuid4().hex[:10]}", name="Org test")
        session.add(org)
        await session.commit()
        return org.id


class _RecordingGateway(LlmGatewayPort):
    """Local fake returning a clarification-only plan; records the effective request."""

    def __init__(self, error: Exception | None = None, tokens: tuple[int, int] = (200, 150)):
        self.requests: list[GatewayRequest] = []
        self.error = error
        self.tokens = tokens

    @property
    def provider_id(self) -> str:
        return "antigravity"

    async def generate_structured(self, request: GatewayRequest) -> GatewayResponse:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return GatewayResponse(
            provider=request.provider,
            model=request.model,
            is_simulated=False,
            structured_output={
                "request_assessment": "ambiguous",
                "detected_intent": "clarification",
                "summary_reply": "Pouvez-vous préciser ?",
                "clarification_questions": ["Quel livrable ?"],
                "proposed_missions": [],
            },
            usage=GatewayUsage(
                input_tokens=self.tokens[0],
                output_tokens=self.tokens[1],
                total_tokens=sum(self.tokens),
            ),
        )


# --------------------------------------------------------------------------- AUD-01 (DAG)


def test_dag_mission_depends_on_later_mission_is_ordered() -> None:
    m0 = _draft(0, deps=[1])
    m1 = _draft(1)
    _validate_plan_dag([m0, m1])
    assert [m.ref_index for m in topological_order_drafts([m0, m1])] == [1, 0]


def test_dag_subtask_depends_on_sibling_subtask() -> None:
    s0, s1 = _draft(0), _draft(1, deps=[0])
    m = _draft(0, subs=[s1, s0])
    _validate_plan_dag([m])
    assert [s.ref_index for s in topological_order_drafts(m.subtasks)] == [0, 1]


def test_dag_subtask_depends_on_external_mission() -> None:
    m0 = _draft(0)
    m1 = _draft(1, subs=[_draft(0, mission_deps=[0])])
    _validate_plan_dag([m0, m1])  # accepted


def test_dag_subtask_cannot_depend_on_own_parent_mission() -> None:
    m0 = _draft(0, subs=[_draft(0, mission_deps=[0])])
    with pytest.raises(ValueError, match="own parent"):
        _validate_plan_dag([m0])


def test_dag_rejects_unknown_and_self_references() -> None:
    with pytest.raises(ValueError, match="unknown ref_index"):
        _validate_plan_dag([_draft(0, deps=[9])])
    with pytest.raises(ValueError, match="itself"):
        _validate_plan_dag([_draft(0, deps=[0])])
    with pytest.raises(ValueError, match="unknown sibling"):
        _validate_plan_dag([_draft(0, subs=[_draft(0, deps=[5])])])
    with pytest.raises(ValueError, match="itself"):
        _validate_plan_dag([_draft(0, subs=[_draft(0, deps=[0])])])
    with pytest.raises(ValueError, match="unknown mission"):
        _validate_plan_dag([_draft(0, subs=[_draft(0, mission_deps=[7])])])
    # Reference spaces are not interchangeable: missions cannot use the sub-task field.
    with pytest.raises(ValueError, match="depends_on_mission_indices"):
        _validate_plan_dag([_draft(0, mission_deps=[0])])


def test_dag_detects_cycles_in_global_graph() -> None:
    with pytest.raises(ValueError, match="cycle"):
        _validate_plan_dag([_draft(0, deps=[1]), _draft(1, deps=[0])])
    # Logical cycle through hierarchy: M0 -> M1 -> (contains) S1.0 -> M0
    m0 = _draft(0, deps=[1])
    m1 = _draft(1, subs=[_draft(0, mission_deps=[0])])
    with pytest.raises(ValueError, match="cycle"):
        _validate_plan_dag([m0, m1])


async def _insert_draft(missions: list[PlannedMissionDraft]) -> uuid.UUID:
    async with get_session_factory()() as session:
        org = await OrganizationRepository(session).get_organization_by_slug("nexora")
        ceo = (await session.execute(select(User.id).where(User.role == "ceo"))).scalars().first()
        assert org is not None
        analysis = AwaAnalysisResult(
            planner_mode="antigravity_llm",
            ai_gateway_connected=True,
            request_assessment="valid",
            detected_intent="test",
            summary_reply="plan",
            targeted_departments=[],
            missing_information=[],
            sensitive_actions_detected=[],
            proposed_missions=missions,
        )
        draft = AwaPlanDraft(
            organization_id=org.id,
            created_by_user_id=ceo,
            title="Draft DAG",
            ceo_request="req",
            conversation_context="",
            status="PENDING_CEO_APPROVAL",
            request_assessment="valid",
            planner_mode="antigravity_llm",
            ai_gateway_connected=True,
            tool_permission_policy="strict",
            auto_execution_enabled=False,
            confidence_score=0.9,
            overall_complexity="medium",
            analysis_payload=analysis.model_dump(mode="json"),
        )
        session.add(draft)
        await session.commit()
        return draft.id


async def test_approval_persists_hierarchical_dependencies_in_postgres(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    headers = await _login_ceo(api_client, configured_test_env)
    tag = uuid.uuid4().hex[:6]
    # M0 (audiovisual) depends on later M1 (development); M2 has two sub-tasks:
    # S2.1 depends on sibling S2.0 AND on external mission M0.
    m0 = _draft(0, deps=[1], dept="audiovisual", agent="fatou", title=f"Video {tag}")
    m1 = _draft(1, title=f"API {tag}")
    m2 = _draft(
        2,
        dept="social-media",
        agent="aminata",
        title=f"Social {tag}",
        subs=[
            _draft(0, dept="social-media", agent="aminata", title=f"Sub0 {tag}"),
            _draft(
                1,
                deps=[0],
                mission_deps=[0],
                dept="social-media",
                agent="aminata",
                title=f"Sub1 {tag}",
            ),
        ],
    )
    draft_id = await _insert_draft([m2, m0, m1])
    resp = await api_client.post(
        f"/api/v1/awa/drafts/{draft_id}/approve",
        headers=headers,
        json={"reason": "Validation DAG hiérarchique", "project_skills_to_workspaces": False},
    )
    assert resp.status_code == 200, resp.text
    created = {m["title"]: m for m in resp.json()["created_missions"]}
    assert len(created) == 5
    sub0, sub1 = created[f"Sub0 {tag}"], created[f"Sub1 {tag}"]
    assert sub1["parent_mission_id"] == created[f"Social {tag}"]["id"]

    ids = [uuid.UUID(m["id"]) for m in created.values()]
    async with get_session_factory()() as session:
        rows = (
            await session.execute(
                select(MissionDependency).where(MissionDependency.mission_id.in_(ids))
            )
        ).scalars().all()
        edges = {(str(r.mission_id), str(r.depends_on_mission_id)) for r in rows}
        assert edges == {
            (created[f"Video {tag}"]["id"], created[f"API {tag}"]["id"]),
            (sub1["id"], sub0["id"]),
            (sub1["id"], created[f"Video {tag}"]["id"]),
        }
        # Data-model coherence: every edge stays inside the created set, no self loop.
        assert all(r.mission_id != r.depends_on_mission_id for r in rows)
        assert all(r.depends_on_mission_id in set(ids) for r in rows)


async def test_approval_rejects_inconsistent_graph_without_creating_missions(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    headers = await _login_ceo(api_client, configured_test_env)
    tag = uuid.uuid4().hex[:6]
    bad = _draft(0, title=f"Bad {tag}", subs=[_draft(0, mission_deps=[0], title=f"BadSub {tag}")])
    draft_id = await _insert_draft([bad])
    async with get_session_factory()() as session:
        before = (await session.execute(select(func.count()).select_from(Mission))).scalar_one()
    resp = await api_client.post(
        f"/api/v1/awa/drafts/{draft_id}/approve",
        headers=headers,
        json={"reason": "Doit échouer", "project_skills_to_workspaces": False},
    )
    assert resp.status_code == 409
    assert "incohérent" in resp.json()["detail"]
    async with get_session_factory()() as session:
        after = (await session.execute(select(func.count()).select_from(Mission))).scalar_one()
        assert after == before
        draft = await session.get(AwaPlanDraft, draft_id)
        assert draft is not None and draft.status == "PENDING_CEO_APPROVAL"


# --------------------------------------------------------------------------- AUD-02


async def test_analyze_conversation_id_access_control(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    headers = await _login_ceo(api_client, configured_test_env)

    created = await api_client.post(
        "/api/v1/awa/conversations", headers=headers, json={"title": "Conv CEO AUD-02"}
    )
    assert created.status_code == 201
    own_id = created.json()["conversation"]["id"]

    body = {"ceo_request": "Créer une API REST Python sécurisée avec tests pour un client B2B."}

    # absent conversation_id
    ok_none = await api_client.post("/api/v1/awa/analyze", headers=headers, json=body)
    assert ok_none.status_code == 201
    assert ok_none.json()["conversation_id"] is None

    # valid conversation of the CEO
    ok_own = await api_client.post(
        "/api/v1/awa/analyze", headers=headers, json={**body, "conversation_id": own_id}
    )
    assert ok_own.status_code == 201
    assert ok_own.json()["conversation_id"] == own_id

    # nonexistent conversation
    missing = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={**body, "conversation_id": str(uuid.uuid4())},
    )
    assert missing.status_code == 404

    async with get_session_factory()() as session:
        org = await OrganizationRepository(session).get_organization_by_slug("nexora")
        awa = (await session.execute(select(Agent).where(Agent.slug == "awa"))).scalar_one()
        assert org is not None
        other_ceo = await UserRepository(session).create(
            email=f"ceo2-{uuid.uuid4().hex[:6]}@nexora.dev",
            full_name="Other CEO",
            password_hash=hash_password("Other-CEO-Pass-123!"),
            role="ceo",
        )
        ceo_role = (
            await session.execute(select(Role).where(Role.name == "ceo"))
        ).scalar_one()
        session.add(UserRole(user_id=other_ceo.id, role_id=ceo_role.id))
        other_org_id = await _new_org_in_session(session)
        conv_other_user = Conversation(
            organization_id=org.id,
            owner_user_id=other_ceo.id,
            agent_id=awa.id,
            title="Conv autre CEO",
        )
        conv_other_org = Conversation(
            organization_id=other_org_id,
            owner_user_id=other_ceo.id,
            agent_id=awa.id,
            title="Conv autre org",
        )
        session.add_all([conv_other_user, conv_other_org])
        await session.commit()
        other_user_conv, other_org_conv = conv_other_user.id, conv_other_org.id
        other_token, _, _ = create_access_token(
            subject=str(other_ceo.id),
            email=other_ceo.email,
            role=other_ceo.role,
            settings=get_settings(),
        )

    third_party = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={**body, "conversation_id": str(other_user_conv)},
    )
    other_org = await api_client.post(
        "/api/v1/awa/analyze",
        headers=headers,
        json={**body, "conversation_id": str(other_org_conv)},
    )
    assert third_party.status_code == 404
    assert other_org.status_code == 404
    # Indistinguishable from a nonexistent conversation (no existence oracle)
    assert third_party.json() == missing.json() == other_org.json()

    # The legitimate owner (other CEO) must be able to use their own conversation
    ok_other = await api_client.post(
        "/api/v1/awa/analyze",
        headers={"Authorization": f"Bearer {other_token}"},
        json={**body, "conversation_id": str(other_user_conv)},
    )
    assert ok_other.status_code == 201

    async with get_session_factory()() as session:
        leaked = (
            await session.execute(
                select(func.count())
                .select_from(AwaPlanDraft)
                .where(AwaPlanDraft.conversation_id.in_([other_org_conv]))
            )
        ).scalar_one()
        assert leaked == 0


async def _new_org_in_session(session: Any) -> uuid.UUID:
    org = Organization(slug=f"org-{uuid.uuid4().hex[:10]}", name="Org tierce")
    session.add(org)
    await session.flush()
    return org.id


# --------------------------------------------------------------------------- AUD-03/04 pricing


def test_cost_resolution_distinguishes_known_estimated_local_and_unknown() -> None:
    s = get_settings().model_copy(
        update={
            "AI_MODEL_PRICING_JSON": {
                "antigravity:priced-model": {
                    "input_per_1m_usd": 1.0,
                    "output_per_1m_usd": 2.0,
                }
            }
        }
    )
    usage = GatewayUsage(input_tokens=200, output_tokens=150, total_tokens=350)

    unknown = resolve_usage_cost(
        settings=s, provider="antigravity", model="unpriced", usage=usage
    )
    assert unknown.cost_status == "unavailable"
    assert unknown.estimated_cost_usd is None  # never 0.0
    assert unknown.total_tokens == 350

    est = resolve_usage_cost(
        settings=s, provider="antigravity", model="priced-model", usage=usage
    )
    assert est.cost_status == "estimated"
    assert est.estimated_cost_usd == pytest.approx(0.0005)

    local = resolve_usage_cost(settings=s, provider="ollama", model="llama3.2", usage=usage)
    assert local.cost_status == "local_free"
    assert local.estimated_cost_usd == 0.0
    assert local.total_tokens == 350  # tokens still accounted


# --------------------------------------------------------------------------- AUD-03/04 budget


def _settings(**over: Any):  # type: ignore[no-untyped-def]
    return get_settings().model_copy(update=over)


_PRICING = {
    "antigravity:gemini-4-hydrogen-low": {"input_per_1m_usd": 1.0, "output_per_1m_usd": 2.0}
}


async def _reserve(settings: Any, org_id: uuid.UUID, *, now: datetime | None = None) -> Any:
    async with get_session_factory()() as session:
        svc = AiBudgetService(session, settings)
        try:
            res = await svc.reserve(
                organization_id=org_id,
                user_id=None,
                conversation_id=None,
                provider="antigravity",
                model="gemini-4-hydrogen-low",
                now_utc=now,
            )
            return res.id
        except HTTPException as exc:
            return exc.status_code


async def _account(org_id: uuid.UUID, period: str) -> AiBudgetAccount:
    async with get_session_factory()() as session:
        return (
            await session.execute(
                select(AiBudgetAccount).where(
                    AiBudgetAccount.organization_id == org_id,
                    AiBudgetAccount.period_month == period,
                )
            )
        ).scalar_one()


async def test_budget_disabled_reserves_and_reconciles_tokens(
    api_client: AsyncClient,
) -> None:
    org = await _new_org()
    s = _settings(AI_MONTHLY_BUDGET_USD=0.0, AI_MONTHLY_TOKEN_LIMIT=0)
    res_id = await _reserve(s, org)
    assert isinstance(res_id, uuid.UUID)
    async with get_session_factory()() as session:
        svc = AiBudgetService(session, s)
        usage = await svc.commit_reservation(
            reservation_id=res_id,
            raw_usage={"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
            provider="antigravity",
            model="gemini-4-hydrogen-low",
        )
        await session.commit()
    assert usage.cost_status == "unavailable" and usage.estimated_cost_usd is None
    acct = await _account(org, datetime.now(UTC).strftime("%Y-%m"))
    assert acct.reserved_tokens == 0 and acct.spent_tokens == 150
    assert acct.unknown_cost_calls == 1 and acct.spent_usd == 0.0
    async with get_session_factory()() as session:
        res = await session.get(AiBudgetReservation, res_id)
        assert res is not None and res.status == "COMMITTED" and res.actual_tokens == 150


async def test_budget_available_then_reached_and_reconciled_usd(
    api_client: AsyncClient,
) -> None:
    org = await _new_org()
    # envelope = 4096 tokens * max(1, 2)/1e6 = 0.008192 USD
    s = _settings(AI_MONTHLY_BUDGET_USD=0.01, AI_MODEL_PRICING_JSON=_PRICING)
    first = await _reserve(s, org)
    assert isinstance(first, uuid.UUID)
    assert await _reserve(s, org) == 429  # 2 * 0.008192 > 0.01 -> refused
    async with get_session_factory()() as session:
        await AiBudgetService(session, s).commit_reservation(
            reservation_id=first,
            raw_usage={"input_tokens": 200, "output_tokens": 150, "total_tokens": 350},
            provider="antigravity",
            model="gemini-4-hydrogen-low",
        )
        await session.commit()
    acct = await _account(org, datetime.now(UTC).strftime("%Y-%m"))
    assert acct.reserved_usd == 0.0
    assert acct.spent_usd == pytest.approx(0.0005)  # reconciled to actual, not envelope
    # Budget freed by reconciliation: a new reservation now fits.
    assert isinstance(await _reserve(s, org), uuid.UUID)


async def test_budget_refuses_when_cost_unknown_and_usd_budget_active(
    api_client: AsyncClient,
) -> None:
    org = await _new_org()
    s = _settings(AI_MONTHLY_BUDGET_USD=5.0, AI_MODEL_PRICING_JSON={})
    assert await _reserve(s, org) == 409
    async with get_session_factory()() as session:
        n = (
            await session.execute(
                select(func.count())
                .select_from(AiBudgetReservation)
                .where(AiBudgetReservation.organization_id == org)
            )
        ).scalar_one()
        assert n == 0  # nothing reserved, provider never called


async def test_token_limit_reached_and_independent_organizations(
    api_client: AsyncClient,
) -> None:
    org_a, org_b = await _new_org(), await _new_org()
    s = _settings(AI_MONTHLY_TOKEN_LIMIT=5000, AI_DEFAULT_RESERVATION_TOKENS=4096)
    assert isinstance(await _reserve(s, org_a), uuid.UUID)
    assert await _reserve(s, org_a) == 429  # 8192 > 5000
    assert isinstance(await _reserve(s, org_b), uuid.UUID)  # independent ledger


async def test_concurrent_reservations_never_exceed_envelope(
    api_client: AsyncClient,
) -> None:
    org = await _new_org()
    s = _settings(AI_MONTHLY_TOKEN_LIMIT=10_000, AI_DEFAULT_RESERVATION_TOKENS=4096)
    results = await asyncio.gather(*[_reserve(s, org) for _ in range(8)])
    ok = [r for r in results if isinstance(r, uuid.UUID)]
    refused = [r for r in results if r == 429]
    assert len(ok) == 2 and len(refused) == 6  # 2 * 4096 <= 10000 < 3 * 4096
    acct = await _account(org, datetime.now(UTC).strftime("%Y-%m"))
    assert acct.reserved_tokens == 2 * 4096 <= 10_000

    # Same guarantee for the USD envelope (pricing configured, 0.02 USD budget).
    org2 = await _new_org()
    s2 = _settings(AI_MONTHLY_BUDGET_USD=0.02, AI_MODEL_PRICING_JSON=_PRICING)
    results2 = await asyncio.gather(*[_reserve(s2, org2) for _ in range(6)])
    assert sum(isinstance(r, uuid.UUID) for r in results2) == 2  # 3 * 0.008192 > 0.02
    acct2 = await _account(org2, datetime.now(UTC).strftime("%Y-%m"))
    assert acct2.reserved_usd <= 0.02 + 1e-9


async def test_month_rollover_uses_separate_period(api_client: AsyncClient) -> None:
    org = await _new_org()
    s = _settings(AI_MONTHLY_TOKEN_LIMIT=5000)
    # Pin a fixed far-future month so the 'now' sweep never expires these.
    jan = datetime(2090, 1, 31, 23, 59, 30, tzinfo=UTC)
    feb = datetime(2090, 2, 1, 0, 0, 1, tzinfo=UTC)
    assert isinstance(await _reserve(s, org, now=jan), uuid.UUID)
    assert await _reserve(s, org, now=jan) == 429
    assert isinstance(await _reserve(s, org, now=feb), uuid.UUID)  # fresh February account
    assert (await _account(org, "2090-01")).reserved_tokens == 4096
    assert (await _account(org, "2090-02")).reserved_tokens == 4096


async def test_abandoned_reservation_is_recovered(api_client: AsyncClient) -> None:
    org = await _new_org()
    s = _settings(AI_MONTHLY_TOKEN_LIMIT=5000, AI_RESERVATION_TTL_SECONDS=30)
    now = datetime.now(UTC)
    abandoned = await _reserve(s, org, now=now - timedelta(seconds=120))  # TTL long expired
    assert isinstance(abandoned, uuid.UUID)
    # Without recovery the next call would exceed 5000; the sweep frees the stale envelope.
    assert isinstance(await _reserve(s, org, now=now), uuid.UUID)
    async with get_session_factory()() as session:
        res = await session.get(AiBudgetReservation, abandoned)
        assert res is not None and res.status == "EXPIRED"
    acct = await _account(org, now.strftime("%Y-%m"))
    assert acct.reserved_tokens == 4096
    # Late settlement of an expired reservation is still accounted for exactly once.
    async with get_session_factory()() as session:
        await AiBudgetService(session, s).commit_reservation(
            reservation_id=abandoned,
            raw_usage={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
            provider="antigravity",
            model="gemini-4-hydrogen-low",
        )
        await session.commit()
        await AiBudgetService(session, s).commit_reservation(
            reservation_id=abandoned,
            raw_usage={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
            provider="antigravity",
            model="gemini-4-hydrogen-low",
        )
        await session.commit()
    acct = await _account(org, now.strftime("%Y-%m"))
    assert acct.spent_tokens == 15 and acct.reserved_tokens == 4096


@pytest.mark.parametrize(
    "error",
    [GatewayNetworkError("réseau coupé"), GatewayTimeoutError("délai dépassé")],
)
async def test_provider_failure_releases_reservation_via_api(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
    error: Exception,
) -> None:
    headers = await _login_ceo(api_client, configured_test_env)
    gw = _RecordingGateway(error=error)
    live_app = api_client._transport.app  # type: ignore[attr-defined]
    live_app.dependency_overrides[get_awa_llm_gateway] = lambda: gw
    try:
        resp = await api_client.post(
            "/api/v1/awa/conversations",
            headers=headers,
            json={"title": "Echec fournisseur", "initial_message": "Lancer une plateforme."},
        )
    finally:
        live_app.dependency_overrides.clear()
    assert resp.status_code in {502, 504}
    async with get_session_factory()() as session:
        org = await OrganizationRepository(session).get_organization_by_slug("nexora")
        assert org is not None
        stuck = (
            await session.execute(
                select(func.count())
                .select_from(AiBudgetReservation)
                .where(
                    AiBudgetReservation.organization_id == org.id,
                    AiBudgetReservation.status == "RESERVED",
                    AiBudgetReservation.failure_reason == "",
                )
            )
        ).scalar_one()
        assert stuck == 0
        released = (
            await session.execute(
                select(AiBudgetReservation)
                .where(
                    AiBudgetReservation.organization_id == org.id,
                    AiBudgetReservation.status == "RELEASED",
                )
                .order_by(AiBudgetReservation.created_at.desc())
            )
        ).scalars().first()
        assert released is not None and error.__class__.__name__ in released.failure_reason or (
            released is not None and released.failure_reason
        )
        acct = (
            await session.execute(
                select(AiBudgetAccount).where(AiBudgetAccount.organization_id == org.id)
            )
        ).scalars().all()
        assert all(a.reserved_tokens >= 0 and a.reserved_usd >= 0 for a in acct)


async def test_conversation_turn_reserves_and_reconciles_actual_tokens(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    headers = await _login_ceo(api_client, configured_test_env)
    async with get_session_factory()() as session:
        org = await OrganizationRepository(session).get_organization_by_slug("nexora")
        assert org is not None
        org_id = org.id
    period = datetime.now(UTC).strftime("%Y-%m")
    before = await _account_or_none(org_id, period)
    gw = _RecordingGateway(tokens=(120, 80))
    live_app = api_client._transport.app  # type: ignore[attr-defined]
    live_app.dependency_overrides[get_awa_llm_gateway] = lambda: gw
    try:
        resp = await api_client.post(
            "/api/v1/awa/conversations",
            headers=headers,
            json={"title": "Reconciliation", "initial_message": "Lancer une plateforme."},
        )
    finally:
        live_app.dependency_overrides.clear()
    assert resp.status_code == 201
    after = await _account(org_id, period)
    assert after.spent_tokens - (before.spent_tokens if before else 0) == 200
    assert after.reserved_tokens == (before.reserved_tokens if before else 0)
    st = (await api_client.get("/api/v1/awa/llm/status", headers=headers)).json()
    assert st["monthly_token_limit"] == get_settings().AI_MONTHLY_TOKEN_LIMIT
    assert st["monthly_usage"]["total_tokens"] >= 200
    assert st["budget_protection"] in {"disabled", "usd", "tokens", "usd+tokens"}


async def _account_or_none(org_id: uuid.UUID, period: str) -> AiBudgetAccount | None:
    async with get_session_factory()() as session:
        return (
            await session.execute(
                select(AiBudgetAccount).where(
                    AiBudgetAccount.organization_id == org_id,
                    AiBudgetAccount.period_month == period,
                )
            )
        ).scalar_one_or_none()


# --------------------------------------------------------------------------- AUD-05 routing


def _service(**over: Any) -> AwaPlanningService:
    return AwaPlanningService(session=None, settings=_settings(**over))  # type: ignore[arg-type]


def test_routing_without_override_uses_server_configuration() -> None:
    svc = _service()
    s = svc.settings
    assert svc._resolve_effective_routing(
        requested_provider=None, requested_model=None, requested_effort=None
    ) == (s.AWA_PLANNER_PROVIDER, s.AWA_PLANNER_MODEL, s.AWA_PLANNER_EFFORT)
    # Sending the exact configured values is not an override.
    assert svc._resolve_effective_routing(
        requested_provider=s.AWA_PLANNER_PROVIDER,
        requested_model=s.AWA_PLANNER_MODEL,
        requested_effort=s.AWA_PLANNER_EFFORT,
    )[0] == s.AWA_PLANNER_PROVIDER


def test_routing_client_override_refused_by_default() -> None:
    svc = _service(
        AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE=False,
        OLLAMA_PLANNING_ENABLED=True,
        ANTIGRAVITY_PLANNING_ENABLED=False,
    )
    for kwargs in (
        {"requested_provider": "ollama", "requested_model": None, "requested_effort": None},
        {"requested_provider": None, "requested_model": "gemini-4-neon-high",
         "requested_effort": None},
        {"requested_provider": None, "requested_model": None, "requested_effort": "max"},
    ):
        with pytest.raises(HTTPException) as exc:
            svc._resolve_effective_routing(**kwargs)
        assert exc.value.status_code == 403


def test_routing_override_validation_when_server_allows_it() -> None:
    base = {
        "AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE": True,
        "OLLAMA_PLANNING_ENABLED": True,
    }
    svc = _service(**base)
    # explicitly allowed Ollama configuration
    assert svc._resolve_effective_routing(
        requested_provider="ollama", requested_model="llama3.2", requested_effort="low"
    ) == ("ollama", "llama3.2", "low")
    # unknown model
    with pytest.raises(HTTPException) as exc:
        svc._resolve_effective_routing(
            requested_provider="antigravity",
            requested_model="gpt-unknown-9000",
            requested_effort=None,
        )
    assert exc.value.status_code == 400
    # unsupported provider
    with pytest.raises(HTTPException) as exc:
        svc._resolve_effective_routing(
            requested_provider="openai", requested_model="x-model", requested_effort=None
        )
    assert exc.value.status_code == 400
    # Ollama not enabled server-side even though overrides are allowed
    svc2 = _service(AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE=True, OLLAMA_PLANNING_ENABLED=False)
    with pytest.raises(HTTPException) as exc:
        svc2._resolve_effective_routing(
            requested_provider="ollama", requested_model="llama3.2", requested_effort=None
        )
    assert exc.value.status_code == 403


def test_routing_invalid_effort_rejected_by_schema() -> None:
    with pytest.raises(ValidationError):
        AwaConversationMessageRequest(content="Bonjour Awa", effort="turbo")  # type: ignore[arg-type]


async def test_gateway_receives_effective_server_values_and_blocks_overrides(
    api_client: AsyncClient, configured_test_env: dict[str, str]
) -> None:
    headers = await _login_ceo(api_client, configured_test_env)
    s = get_settings()
    gw = _RecordingGateway()
    live_app = api_client._transport.app  # type: ignore[attr-defined]
    live_app.dependency_overrides[get_awa_llm_gateway] = lambda: gw
    try:
        ok = await api_client.post(
            "/api/v1/awa/conversations",
            headers=headers,
            json={"title": "Routage", "initial_message": "Lancer une plateforme."},
        )
        assert ok.status_code == 201
        assert len(gw.requests) == 1
        req = gw.requests[0]
        assert (req.provider, req.model, req.effort) == (
            s.AWA_PLANNER_PROVIDER,
            s.AWA_PLANNER_MODEL,
            s.AWA_PLANNER_EFFORT,
        )
        conv_id = ok.json()["conversation"]["id"]
        # Attempt to bypass ANTIGRAVITY_PLANNING_ENABLED=false by forcing Ollama
        denied = await api_client.post(
            f"/api/v1/awa/conversations/{conv_id}/messages",
            headers=headers,
            json={"content": "Précision supplémentaire.", "provider": "ollama"},
        )
        assert denied.status_code == 403
        assert len(gw.requests) == 1  # gateway never invoked, nothing reserved for it
    finally:
        live_app.dependency_overrides.clear()
    assert s.ANTIGRAVITY_PLANNING_ENABLED is False
    assert s.ANTIGRAVITY_RUNTIME_ENABLED is False


async def test_planning_disabled_blocks_real_antigravity_without_runtime_session(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTIGRAVITY_PLANNING_ENABLED", "false")
    get_settings.cache_clear()
    headers = await _login_ceo(api_client, configured_test_env)
    async with get_session_factory()() as session:
        before = await _count(session, RuntimeSession)
    resp = await api_client.post(
        "/api/v1/awa/conversations",
        headers=headers,
        json={"title": "Planning off", "initial_message": "Lancer une plateforme."},
    )
    assert resp.status_code == 503  # adapter refuses before any process spawn
    async with get_session_factory()() as session:
        after = await _count(session, RuntimeSession)
    assert after == before
    get_settings.cache_clear()


# --------------------------------------------------------------------------- AUD-06


def test_legacy_antigravity_planner_removed() -> None:
    import app.modules.orchestration.awa_planner as module

    assert not hasattr(module, "AntigravityAwaPlanner")
    assert not hasattr(module, "MissionWorkspaceManager")
