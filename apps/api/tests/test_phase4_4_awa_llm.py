from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import select

from app.api.v1.endpoints.awa import get_awa_llm_gateway
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password
from app.database.models.agent import Agent
from app.database.models.audit_log import AuditLog
from app.database.models.mission import MissionDependency
from app.database.models.runtime_session import RuntimeSession
from app.database.models.skill import MissionSkillSelection, Skill
from app.database.session import close_db_engine, get_session_factory, init_db_engine
from app.main import create_app
from app.modules.ai_gateway import (
    AntigravityGatewayAdapter,
    GatewayInvalidOutputError,
    GatewayMessage,
    GatewayNetworkError,
    GatewayRequest,
    GatewayResponse,
    GatewayTimeoutError,
    GatewayTokenLimitError,
    GatewayUnavailableError,
    GatewayUsage,
    LlmGatewayPort,
    extract_json_object,
)
from app.modules.orchestration.llm_planner import (
    LlmGatewayAwaPlanner,
    _ConversationalLlmPlanSchema,
)
from app.modules.orchestration.planner import ApprovedSkillCandidate
from app.modules.runtime.antigravity_adapter import AntigravityRuntimeAdapter
from app.modules.runtime.security import AUTHORIZED_ANTIGRAVITY_BINARY, build_antigravity_cli_args
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.modules.skills.importer import compute_directory_sha256
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.skill_repository import SkillRepository
from app.repositories.user_repository import UserRepository
from app.schemas.runtime import RuntimeInstructionRequest


class _FakePipe:
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = list(lines)

    async def readline(self) -> bytes:
        if self._lines:
            return self._lines.pop(0)
        return b""


class _FakeProc:
    def __init__(self, stdout_lines: list[bytes], stderr_lines: list[bytes], rc: int = 0) -> None:
        self.stdout = _FakePipe(stdout_lines)
        self.stderr = _FakePipe(stderr_lines)
        self.returncode: int | None = rc
        self.pid = 42424

    async def wait(self) -> int:
        return self.returncode if self.returncode is not None else 0

    def send_signal(self, _sig: int) -> None:
        self.returncode = -15

    def kill(self) -> None:
        self.returncode = -9


def _seed_skill_dir(root: Path, slug: str, content: str) -> tuple[Path, str, list[dict[str, Any]]]:
    skill_dir = root / slug
    skill_dir.mkdir(parents=True, exist_ok=True)
    md = skill_dir / "SKILL.md"
    if md.exists():
        os.chmod(md, 0o644)
    md.write_text(content, encoding="utf-8")
    digest, inv, _has, _scripts = compute_directory_sha256(skill_dir, root_boundary=root)
    return skill_dir, digest, inv


async def _login_ceo(client: AsyncClient, env: dict[str, str]) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": env["CEO_EMAIL"], "password": env["CEO_INITIAL_PASSWORD"]},
    )
    assert resp.status_code == 200
    return str(resp.json()["access_token"])


@pytest.mark.asyncio
async def test_antigravity_gateway_adapter_model_recovery_errors_and_no_secret_leak(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "super-secret-jwt-should-never-leak-to-subprocess")
    ws_manager = MissionWorkspaceManager(tmp_path / "workspaces")
    captured_argv: list[list[str]] = []
    captured_envs: list[dict[str, str]] = []

    call_count = 0

    async def fake_exec(*argv: str, **kwargs: Any) -> _FakeProc:
        nonlocal call_count
        call_count += 1
        captured_argv.append(list(argv))
        captured_envs.append(dict(kwargs.get("env") or {}))

        if call_count == 1:
            # First attempt returns malformed non-JSON text -> triggers controlled retry
            lines = [
                json.dumps(
                    {
                        "event": "init",
                        "conversation_id": "ext-conv-1",
                        "init": {"permission_mode": "strict"},
                    }
                ).encode()
                + b"\n",
                json.dumps(
                    {
                        "event": "result",
                        "conversation_id": "ext-conv-1",
                        "result": {"status": "SUCCESS", "response": "not json at all"},
                    }
                ).encode()
                + b"\n",
            ]
            return _FakeProc(lines, [], rc=0)

        # Second attempt returns fenced JSON + telemetry usage
        fenced_payload = (
            "Voici le JSON demandé :\n```json\n"
            + json.dumps(
                {
                    "request_assessment": "valid",
                    "confidence_score": 0.92,
                    "detected_intent": "awa_plan:development",
                    "summary_reply": "Plan structuré prêt.",
                    "proposed_missions": [],
                }
            )
            + "\n```"
        )
        lines = [
            json.dumps(
                {
                    "event": "init",
                    "conversation_id": "ext-conv-1",
                    "init": {"permission_mode": "strict"},
                }
            ).encode()
            + b"\n",
            json.dumps(
                {
                    "event": "result",
                    "conversation_id": "ext-conv-1",
                    "result": {
                        "status": "SUCCESS",
                        "response": fenced_payload,
                        "usage": {"input_tokens": 120, "output_tokens": 60, "total_tokens": 180},
                    },
                }
            ).encode()
            + b"\n",
        ]
        return _FakeProc(lines, [], rc=0)

    adapter = AntigravityRuntimeAdapter(
        workspaces_root=tmp_path / "workspaces",
        binary_path=AUTHORIZED_ANTIGRAVITY_BINARY,
        subprocess_exec=fake_exec,
        require_existing_binary=False,
    )

    # Guard: disabled by default when allow_real_calls=False and runtime is non-simulated
    disabled_gw = AntigravityGatewayAdapter(
        runtime=adapter, workspace_manager=ws_manager, allow_real_calls=False
    )
    req = GatewayRequest(
        provider="antigravity",
        model="gemini-4-hydrogen-low",
        system_prompt="Tu es Awa.",
        messages=[GatewayMessage(role="user", content="Planifie l'API.")],
        retry_attempts=1,
        effort="low",
    )
    with pytest.raises(GatewayUnavailableError):
        await disabled_gw.generate_structured(req)

    # Enabled planning gateway executes cleanly with retry & strict flags
    enabled_gw = AntigravityGatewayAdapter(
        runtime=adapter, workspace_manager=ws_manager, allow_real_calls=True
    )
    resp = await enabled_gw.generate_structured(req)
    assert resp.provider == "antigravity"
    assert resp.model == "gemini-4-hydrogen-low"
    assert resp.attempts_used == 2
    assert resp.usage.total_tokens == 180
    assert resp.external_conversation_id == "ext-conv-1"
    assert resp.structured_output["detected_intent"] == "awa_plan:development"

    argv = captured_argv[0]
    assert "--sandbox" in argv
    assert "--disable-slash-commands" in argv
    assert "--no-server" in argv
    assert "--model" in argv and "gemini-4-hydrogen-low" in argv
    assert "--effort" in argv and "low" in argv
    assert "--dangerously-skip-permissions" not in argv
    assert "JWT_SECRET_KEY" not in captured_envs[0]

    # Token limit error mapping
    async def token_limit_exec(*_argv: str, **_kwargs: Any) -> _FakeProc:
        lines = [
            json.dumps(
                {
                    "event": "result",
                    "result": {
                        "status": "ERROR",
                        "error_code": "TOKEN_LIMIT_EXCEEDED",
                        "error": "Error: context token limit exceeded for model",
                    },
                }
            ).encode()
            + b"\n"
        ]
        return _FakeProc(lines, [], rc=1)

    limit_adapter = AntigravityRuntimeAdapter(
        workspaces_root=tmp_path / "workspaces",
        subprocess_exec=token_limit_exec,
        require_existing_binary=False,
    )
    limit_gw = AntigravityGatewayAdapter(
        runtime=limit_adapter, workspace_manager=ws_manager, allow_real_calls=True
    )
    with pytest.raises(GatewayTokenLimitError):
        await limit_gw.generate_structured(req.model_copy(update={"retry_attempts": 0}))

    # Network / quota error mapping
    async def net_err_exec(*_argv: str, **_kwargs: Any) -> _FakeProc:
        lines = [
            json.dumps(
                {
                    "event": "result",
                    "result": {
                        "status": "ERROR",
                        "error_code": "NETWORK_ERROR",
                        "error": "network connection refused (429)",
                    },
                }
            ).encode()
            + b"\n"
        ]
        return _FakeProc(lines, [], rc=1)

    net_adapter = AntigravityRuntimeAdapter(
        workspaces_root=tmp_path / "workspaces",
        subprocess_exec=net_err_exec,
        require_existing_binary=False,
    )
    net_gw = AntigravityGatewayAdapter(
        runtime=net_adapter, workspace_manager=ws_manager, allow_real_calls=True
    )
    with pytest.raises(GatewayNetworkError):
        await net_gw.generate_structured(req.model_copy(update={"retry_attempts": 0}))

    # Verify extract_json_object helper directly
    assert extract_json_object('{"ok": true}')["ok"] is True
    with pytest.raises(GatewayInvalidOutputError):
        extract_json_object("invalid")


class _ControlledConversationalGateway(LlmGatewayPort):
    """Controlled deterministic test double simulating real multi-turn LLM responses."""

    def __init__(self) -> None:
        self.requests: list[GatewayRequest] = []
        self.fail_next_with: Exception | None = None
        self.return_bad_cycle_once: bool = False

    @property
    def provider_id(self) -> str:
        return "antigravity"

    async def generate_structured(self, request: GatewayRequest) -> GatewayResponse:
        self.requests.append(request)
        if self.fail_next_with is not None:
            err = self.fail_next_with
            self.fail_next_with = None
            raise err

        user_texts = [
            m.content.lower()
            for m in request.messages
            if m.role == "user" and not m.content.startswith("Correction requise")
        ]
        last_user = user_texts[-1] if user_texts else ""
        combined_user = " ".join(user_texts)

        if self.return_bad_cycle_once:
            self.return_bad_cycle_once = False
            # Returns cyclic dependency first -> triggers backend recovery loop
            return GatewayResponse(
                provider="antigravity",
                model=request.model,
                is_simulated=True,
                structured_output={
                    "request_assessment": "valid",
                    "detected_intent": "awa_plan:development",
                    "summary_reply": "Cycle test",
                    "targeted_departments": ["development"],
                    "proposed_missions": [
                        {
                            "ref_index": 0,
                            "title": "Bad Cycle",
                            "description": "d",
                            "objective": "o",
                            "department_slug": "development",
                            "assigned_agent_slug": "moussa",
                            "priority": "normal",
                            "expected_result": "r",
                            "expected_deliverables": ["API"],
                            "acceptance_criteria": ["OK"],
                            "depends_on_indices": [0],
                            "subtasks": [],
                        }
                    ],
                },
            )

        # Turn 1 (short/vague initial message) -> ask clarifying questions
        if "plateforme" in last_user and len(user_texts) == 1:
            payload = {
                "request_assessment": "incomplete",
                "confidence_score": 0.42,
                "detected_intent": "clarification_required:incomplete",
                "summary_reply": (
                    "Pouvez-vous préciser l'objectif principal, la cible et les livrables "
                    "attendus pour cette plateforme ?"
                ),
                "reasoning_explanation": "Périmètre initial trop large sans contrainte technique.",
                "uncertainties": ["Audience cible non définie", "Départements à confirmer"],
                "targeted_departments": [],
                "objectives": ["Lancer une nouvelle plateforme NEXORA"],
                "constraints": [],
                "deliverables": [],
                "missing_information": ["Stack cible", "Audience B2B/B2C", "Délais"],
                "clarification_questions": [
                    "Souhaitez-vous une API backend Python et/ou un portail web ?",
                    "Faut-il prévoir une vidéo de lancement avec Fatou ?",
                ],
                "sensitive_actions_detected": [],
                "required_competencies": [],
                "selected_skill_slugs": [],
                "skill_gaps": [],
                "overall_complexity": "low",
                "proposed_missions": [],
            }
        # Turn 2 -> clarification answered -> still refines with dev mission
        elif "api python fastapi" in last_user and "vidéo" not in combined_user:
            payload = {
                "request_assessment": "valid",
                "confidence_score": 0.86,
                "detected_intent": "awa_plan:development",
                "summary_reply": (
                    "Compris : API Python FastAPI sécurisée B2B avec tests automatisés."
                ),
                "reasoning_explanation": (
                    "L'API nécessite le département Development piloté par Moussa."
                ),
                "uncertainties": [],
                "targeted_departments": ["development"],
                "objectives": ["Concevoir l'API REST FastAPI sécurisée B2B"],
                "constraints": ["Authentification JWT", "Tests automatisés"],
                "deliverables": ["API FastAPI", "Suite pytest"],
                "missing_information": [],
                "clarification_questions": [],
                "sensitive_actions_detected": [],
                "required_competencies": ["backend_api", "security_qa"],
                # Deliberately suggest an APPROVED skill + an unapproved/nonexistent one!
                "selected_skill_slugs": ["WebDev_API_agy", "Evil_Quarantined_agy"],
                "skill_gaps": [],
                "overall_complexity": "medium",
                "proposed_missions": [
                    {
                        "ref_index": 0,
                        "title": "API REST FastAPI B2B — Moussa",
                        "description": "Développer API sécurisée.",
                        "objective": "Livrer API JWT + tests.",
                        "department_slug": "development",
                        "assigned_agent_slug": "moussa",
                        "priority": "high",
                        "expected_result": "API testée et documentée",
                        "expected_deliverables": ["API REST", "Tests pytest"],
                        "acceptance_criteria": ["Coverage >= 80%"],
                        "requires_ceo_approval": False,
                        "depends_on_indices": [],
                        "subtasks": [],
                        "complexity": "medium",
                        "estimated_effort": "1-2j",
                        "required_competencies": ["backend_api"],
                        "selected_skills": [
                            {
                                "skill_id": str(uuid.uuid4()),
                                "slug": "WebDev_API_agy",
                                "name": "WebDev_API_agy",
                                "domain": "development",
                                "sha256_digest": "placeholder",
                            },
                            {
                                "skill_id": str(uuid.uuid4()),
                                "slug": "Evil_Quarantined_agy",
                                "name": "Evil_Quarantined_agy",
                                "domain": "development",
                                "sha256_digest": "placeholder",
                            },
                        ],
                    }
                ],
            }
        else:
            # Scope change / plan generation turn -> 2 dependent missions
            payload = {
                "request_assessment": "valid",
                "confidence_score": 0.94,
                "detected_intent": "awa_plan:development+audiovisual",
                "summary_reply": (
                    "Plan révisé intégrant l'API FastAPI (Moussa) "
                    "puis la vidéo de lancement (Fatou)."
                ),
                "reasoning_explanation": (
                    "La vidéo dépend des captures et fonctionnalités finalisées de l'API."
                ),
                "uncertainties": [],
                "targeted_departments": ["development", "audiovisual"],
                "objectives": [
                    "Livrer l'API FastAPI B2B",
                    "Produire la vidéo de lancement produit",
                ],
                "constraints": ["Authentification JWT", "toolPermission=strict"],
                "deliverables": ["API FastAPI", "Vidéo B2B MP4"],
                "missing_information": [],
                "clarification_questions": [],
                "sensitive_actions_detected": [],
                "required_competencies": ["backend_api", "video_editing"],
                "selected_skill_slugs": ["WebDev_API_agy"],
                "skill_gaps": ["Aucun skill APPROVED audiovisuel disponible pour la vidéo."],
                "overall_complexity": "high",
                "proposed_missions": [
                    {
                        "ref_index": 0,
                        "title": "API REST FastAPI B2B — Moussa",
                        "description": "API sécurisée.",
                        "objective": "Livrer API FastAPI",
                        "department_slug": "development",
                        "assigned_agent_slug": "moussa",
                        "priority": "high",
                        "expected_result": "API testée",
                        "expected_deliverables": ["API REST"],
                        "acceptance_criteria": ["Tests verts"],
                        "requires_ceo_approval": False,
                        "depends_on_indices": [],
                        "subtasks": [],
                        "complexity": "high",
                        "estimated_effort": "1-3j",
                        "required_competencies": ["backend_api"],
                        "selected_skills": [
                            {
                                "skill_id": str(uuid.uuid4()),
                                "slug": "WebDev_API_agy",
                                "name": "WebDev_API_agy",
                                "domain": "development",
                                "sha256_digest": "placeholder",
                            }
                        ],
                    },
                    {
                        "ref_index": 1,
                        "title": "Vidéo produit de lancement — Fatou",
                        "description": "Montage vidéo B2B.",
                        "objective": "Produire teaser vidéo B2B",
                        "department_slug": "audiovisual",
                        "assigned_agent_slug": "fatou",
                        "priority": "normal",
                        "expected_result": "Vidéo 1080p validée",
                        "expected_deliverables": ["Teaser MP4"],
                        "acceptance_criteria": ["Validation CEO"],
                        "requires_ceo_approval": False,
                        "depends_on_indices": [0],
                        "subtasks": [],
                        "complexity": "medium",
                        "estimated_effort": "1j",
                        "required_competencies": ["video_editing"],
                        "selected_skills": [],
                    },
                ],
            }

        return GatewayResponse(
            provider="antigravity",
            model=request.model,
            is_simulated=False,
            structured_output=payload,
            external_conversation_id="ext-awa-thread-1",
            usage=GatewayUsage(input_tokens=200, output_tokens=150, total_tokens=350),
            duration_ms=42,
        )


@pytest.mark.asyncio
async def test_phase4_4_conversational_llm_multi_turn_isolation_sha256_errors_and_rbac(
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

    # Seed 1 verified APPROVED skill + 1 QUARANTINED skill
    async with get_session_factory()() as session:
        org = await OrganizationRepository(session).get_organization_by_slug("nexora")
        assert org is not None

        q_api_dir, q_api_sha, q_api_inv = _seed_skill_dir(
            quarantine_root,
            "WebDev_API_agy",
            "---\nname: WebDev_API_agy\ndescription: FastAPI REST\n---\n# API Skill",
        )
        q_evil_dir, q_evil_sha, q_evil_inv = _seed_skill_dir(
            quarantine_root,
            "Evil_Quarantined_agy",
            "---\nname: Evil_Quarantined_agy\ndescription: Quarantined\n---\n# Evil",
        )
        skill_repo = SkillRepository(session)
        existing_api = await skill_repo.get_by_slug(org.id, "WebDev_API_agy")
        if existing_api is None:
            session.add(
                Skill(
                    organization_id=org.id,
                    slug="WebDev_API_agy",
                    name="WebDev_API_agy",
                    description="FastAPI REST",
                    domain="development",
                    category="Developpement-Web",
                    tags=["api"],
                    source_group="Skills/Developpement-Web",
                    source_relative_path="Skills/Developpement-Web/WebDev_API_agy",
                    canonical_source_path=str(q_api_dir),
                    quarantine_path=str(q_api_dir),
                    file_inventory=q_api_inv,
                    sha256_digest=q_api_sha,
                    source_modified_detected=False,
                    status="APPROVED",
                    risk_level="low",
                    score_total=91,
                )
            )
        else:
            existing_api.quarantine_path = str(q_api_dir)
            existing_api.canonical_source_path = str(q_api_dir)
            existing_api.file_inventory = q_api_inv
            existing_api.sha256_digest = q_api_sha
            existing_api.source_modified_detected = False
            existing_api.status = "APPROVED"

        existing_evil = await skill_repo.get_by_slug(org.id, "Evil_Quarantined_agy")
        if existing_evil is None:
            session.add(
                Skill(
                    organization_id=org.id,
                    slug="Evil_Quarantined_agy",
                    name="Evil_Quarantined_agy",
                    description="Quarantined",
                    domain="development",
                    category="Developpement-Web",
                    tags=["api"],
                    source_group="Skills/Developpement-Web",
                    source_relative_path="Skills/Developpement-Web/Evil_Quarantined_agy",
                    canonical_source_path=str(q_evil_dir),
                    quarantine_path=str(q_evil_dir),
                    file_inventory=q_evil_inv,
                    sha256_digest=q_evil_sha,
                    source_modified_detected=False,
                    status="QUARANTINED",
                    risk_level="high",
                    score_total=30,
                )
            )

        users = UserRepository(session)
        member = await users.get_by_email("member-44@nexora.dev")
        if member is None:
            member = await users.create(
                email="member-44@nexora.dev",
                full_name="Member 44",
                password_hash=hash_password("Member44-Pass-123!"),
                role="member",
            )
        await session.commit()
        await session.refresh(member)
        member_token, _, _ = create_access_token(
            subject=str(member.id),
            email=member.email,
            role=member.role,
            settings=get_settings(),
        )
        rt_count_before = len((await session.execute(select(RuntimeSession))).scalars().all())

    ceo_token = await _login_ceo(api_client, configured_test_env)
    ceo_headers = {"Authorization": f"Bearer {ceo_token}"}
    member_headers = {"Authorization": f"Bearer {member_token}"}

    # Verify LLM status endpoint exposes configured model without calling LLM
    st_resp = await api_client.get("/api/v1/awa/llm/status", headers=ceo_headers)
    assert st_resp.status_code == 200
    st_data = st_resp.json()
    assert st_data["provider"] == "antigravity"
    assert st_data["model"] == "gemini-4-hydrogen-low"
    assert st_data["mission_runtime_enabled"] is False

    # Override dependency on the active api_client FastAPI instance
    gw = _ControlledConversationalGateway()
    live_app = api_client._transport.app  # type: ignore[attr-defined]

    live_app.dependency_overrides[get_awa_llm_gateway] = lambda: gw
    try:
        # RBAC check: member cannot create LLM conversation
        denied = await api_client.post(
            "/api/v1/awa/conversations",
            headers=member_headers,
            json={"title": "Test RBAC", "initial_message": "Créer une plateforme."},
        )
        assert denied.status_code == 403

        # Turn 1: Incomplete initial request -> clarification state
        c_resp = await api_client.post(
            "/api/v1/awa/conversations",
            headers=ceo_headers,
            json={
                "title": "Projet Plateforme NEXORA",
                "initial_message": "Je veux lancer une nouvelle plateforme.",
            },
        )
        assert c_resp.status_code == 201
        conv_a = c_resp.json()
        conv_a_id = conv_a["conversation"]["id"]
        assert conv_a["conversation"]["analysis_state"] == "clarifying"
        assert len(conv_a["conversation"]["missing_information"]) >= 1
        assert len(conv_a["drafts"]) == 1
        assert conv_a["drafts"][0]["status"] == "NEEDS_CLARIFICATION"

        # Turn 2: CEO clarifies + cyclic recovery check -> backend recovers & filters skills
        gw.return_bad_cycle_once = True
        t2_resp = await api_client.post(
            f"/api/v1/awa/conversations/{conv_a_id}/messages",
            headers=ceo_headers,
            json={"content": "C'est une API Python FastAPI sécurisée B2B avec tests."},
        )
        assert t2_resp.status_code == 200
        t2_data = t2_resp.json()
        assert t2_data["conversation"]["analysis_state"] == "draft_generated"
        latest_draft = t2_data["drafts"][0]
        assert latest_draft["turn_type"] == "clarification"
        # Only APPROVED skill survived; Evil_Quarantined_agy stripped & reported in skill_gaps
        assert [s["slug"] for s in latest_draft["selected_approved_skills"]] == ["WebDev_API_agy"]
        assert any("Evil_Quarantined_agy" in g for g in latest_draft["skill_gaps"])

        # Turn 3: Scope modification ("Ajoute aussi une vidéo...") preserving prior history!
        t3_resp = await api_client.post(
            f"/api/v1/awa/conversations/{conv_a_id}/messages",
            headers=ceo_headers,
            json={"content": "Ajoute aussi une vidéo produit de lancement."},
        )
        assert t3_resp.status_code == 200
        t3_data = t3_resp.json()
        assert t3_data["drafts"][0]["turn_type"] == "scope_change"
        assert len(t3_data["drafts"][0]["analysis"]["proposed_missions"]) == 2
        # Verify prior messages were transmitted in context to the LLM gateway
        assert len(gw.requests[-1].messages) >= 5

        # Isolation: Conversation B does not mix with Conversation A
        b_resp = await api_client.post(
            "/api/v1/awa/conversations",
            headers=ceo_headers,
            json={"title": "Conversation Isolée B", "initial_message": "Lancer une plateforme."},
        )
        assert b_resp.status_code == 201
        conv_b_id = b_resp.json()["conversation"]["id"]
        assert conv_b_id != conv_a_id
        assert len(b_resp.json()["messages"]) == 2
        assert b_resp.json()["drafts"][0]["id"] != t3_data["drafts"][0]["id"]

        # Timeout & provider failure handling: preserves CEO message, never fakes plan
        gw.fail_next_with = GatewayTimeoutError("Timeout LLM simulé 60s")
        err_resp = await api_client.post(
            f"/api/v1/awa/conversations/{conv_a_id}/messages",
            headers=ceo_headers,
            json={"content": "Peux-tu aussi vérifier le planning ?"},
        )
        assert err_resp.status_code == 504

        # Resuming conversation after API restart retains full isolated state
        await close_db_engine()
        init_db_engine(get_settings())
        fresh_app = create_app()
        fresh_app.dependency_overrides[get_awa_llm_gateway] = lambda: gw
        try:
            async with AsyncClient(
                transport=ASGITransport(app=fresh_app), base_url="http://testserver"
            ) as fresh_client:
                resumed = await fresh_client.get(
                    f"/api/v1/awa/conversations/{conv_a_id}", headers=ceo_headers
                )
                assert resumed.status_code == 200
                assert any(
                    "vérifier le planning" in m["content"] for m in resumed.json()["messages"]
                )

                # Approve draft -> zero automatic mission execution!
                draft_to_approve = t3_data["drafts"][0]["id"]
                app_resp = await fresh_client.post(
                    f"/api/v1/awa/drafts/{draft_to_approve}/approve",
                    headers=ceo_headers,
                    json={"reason": "Plan LLM approuvé par le CEO."},
                )
                assert app_resp.status_code == 200
                assert app_resp.json()["auto_execution_triggered"] is False
                assert app_resp.json()["projected_skills_count"] == 1

                # Live SHA-256 tamper check: modify quarantine file -> excluded on next turn
                os.chmod(q_api_dir / "SKILL.md", 0o644)
                (q_api_dir / "SKILL.md").write_text("# TAMPERED", encoding="utf-8")
                tamper_turn = await fresh_client.post(
                    f"/api/v1/awa/conversations/{conv_b_id}/messages",
                    headers=ceo_headers,
                    json={"content": "C'est une API Python FastAPI sécurisée B2B."},
                )
                assert tamper_turn.status_code == 200
                tamper_draft = tamper_turn.json()["drafts"][0]
                assert tamper_draft["selected_approved_skills"] == []
                assert any("SHA-256 modifié" in g for g in tamper_draft["skill_gaps"])
        finally:
            fresh_app.dependency_overrides.clear()
    finally:
        live_app.dependency_overrides.clear()

    # Verify zero new runtime sessions and all 18 specialists still disabled
    async with get_session_factory()() as session:
        rt_after = (await session.execute(select(RuntimeSession))).scalars().all()
        assert len(rt_after) == rt_count_before
        specialists = (await session.execute(select(Agent).where(Agent.phase == 2))).scalars().all()
        assert len(specialists) == 18
        assert all(not s.is_enabled and not s.is_executable for s in specialists)
        llm_err_audits = (
            await session.execute(select(AuditLog).where(AuditLog.action == "awa.llm.error"))
        ).scalars().all()
        assert len(llm_err_audits) >= 1


def test_phase4_4_1_gemini_hydrogen_config_cli_flags_and_non_recursive_schema(
    tmp_path: Path,
) -> None:
    """Validate Gemini Hydrogen defaults, strict Antigravity CLI flags, and non-recursive schema."""
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL="postgresql+asyncpg://u:p@127.0.0.1:5442/db",
        REDIS_URL="redis://127.0.0.1:6380/0",
        JWT_SECRET_KEY="x" * 32,
        CEO_EMAIL="ceo@nexora.dev",
        CEO_INITIAL_PASSWORD="StrongLocalPassword123!",
        _env_file=None,
    )
    assert settings.AWA_PLANNER_PROVIDER == "antigravity"
    assert settings.AWA_PLANNER_MODEL == "gemini-4-hydrogen-low"
    assert settings.AWA_PLANNER_EFFORT == "low"
    assert settings.ANTIGRAVITY_PLANNING_ENABLED is False
    assert settings.ANTIGRAVITY_RUNTIME_ENABLED is False

    # Reject unsupported planner provider or unsafe model token
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="test",
            DATABASE_URL="postgresql+asyncpg://u:p@127.0.0.1:5442/db",
            REDIS_URL="redis://127.0.0.1:6380/0",
            JWT_SECRET_KEY="x" * 32,
            CEO_EMAIL="ceo@nexora.dev",
            CEO_INITIAL_PASSWORD="StrongLocalPassword123!",
            AWA_PLANNER_PROVIDER="unknown-cloud",
            _env_file=None,
        )
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="test",
            DATABASE_URL="postgresql+asyncpg://u:p@127.0.0.1:5442/db",
            REDIS_URL="redis://127.0.0.1:6380/0",
            JWT_SECRET_KEY="x" * 32,
            CEO_EMAIL="ceo@nexora.dev",
            CEO_INITIAL_PASSWORD="StrongLocalPassword123!",
            AWA_PLANNER_MODEL="gemini-4-hydrogen-low --dangerously-skip-permissions",
            _env_file=None,
        )

    # Verify generated JSON schema is non-recursive and contains zero anyOf nullable unions
    schema = _ConversationalLlmPlanSchema.model_json_schema()
    defs = schema.get("$defs") or {}
    assert set(defs.keys()) == {"_LlmMissionDraftSchema", "_LlmSubtaskDraftSchema"}

    def _walk(node: Any, seen_refs: tuple[str, ...] = ()) -> None:
        if isinstance(node, dict):
            assert "anyOf" not in node
            ref = node.get("$ref")
            if isinstance(ref, str):
                assert ref not in seen_refs
                def_name = ref.split("/")[-1]
                assert def_name in defs
                _walk(defs[def_name], seen_refs + (ref,))
            for v in node.values():
                _walk(v, seen_refs)
        elif isinstance(node, list):
            for item in node:
                _walk(item, seen_refs)

    _walk(schema)

    # Verify exact Antigravity CLI flags built for gemini-4-hydrogen-low
    ws_root = tmp_path / "workspaces"
    ws_dir = ws_root / "awa-gemini"
    (ws_dir / "work").mkdir(parents=True, exist_ok=True)
    rt_req = RuntimeInstructionRequest(
        prompt="Test",
        agent_slug="awa",
        workspace_path=ws_dir,
        sandbox_enabled=True,
        tool_permission="strict",
        disable_slash_commands=True,
        no_server=True,
        use_plan_mode=False,
        json_schema=schema,
        model_name="gemini-4-hydrogen-low",
        effort="low",
    )
    argv = build_antigravity_cli_args(
        binary_path=AUTHORIZED_ANTIGRAVITY_BINARY,
        request=rt_req,
        workspaces_root=ws_root,
    )
    assert argv[0] == str(AUTHORIZED_ANTIGRAVITY_BINARY)
    assert "--sandbox" in argv
    assert "--no-server" in argv
    assert "--disable-slash-commands" in argv
    assert "--mode" not in argv
    assert "--dangerously-skip-permissions" not in argv
    assert argv[argv.index("--settings") + 1] == '{"toolPermission":"strict","agentMode":""}'
    assert argv[argv.index("--model") + 1] == "gemini-4-hydrogen-low"
    assert argv[argv.index("--effort") + 1] == "low"
    assert "--json-schema" in argv

    # Verify 1-level subtask schema converts to PlannedMissionDraft with APPROVED skill resolution
    planner = LlmGatewayAwaPlanner(
        gateway=_ControlledConversationalGateway(),
        provider="antigravity",
        model="gemini-4-hydrogen-low",
        effort="low",
    )
    cand = ApprovedSkillCandidate(
        skill_id=uuid.uuid4(),
        slug="WebDev_API_agy",
        name="WebDev_API_agy",
        domain="development",
        category="Backend",
        score_total=92,
        sha256_digest="a" * 64,
        status="APPROVED",
    )
    res = planner._validate_and_sanitize_output(
        raw_struct={
            "request_assessment": "valid",
            "detected_intent": "awa_plan:development",
            "summary_reply": "Plan prêt avec sous-tâche.",
            "targeted_departments": ["development"],
            "selected_skill_slugs": ["WebDev_API_agy", "Unapproved_Fake_agy"],
            "proposed_missions": [
                {
                    "ref_index": 0,
                    "title": "Mission principale API",
                    "description": "Backend FastAPI",
                    "objective": "Livrer API",
                    "department_slug": "development",
                    "assigned_agent_slug": "moussa",
                    "expected_result": "API prête",
                    "selected_skill_slugs": ["WebDev_API_agy", "Unapproved_Fake_agy"],
                    "subtasks": [
                        {
                            "ref_index": 1,
                            "title": "Sous-tâche tests pytest",
                            "description": "Écrire tests",
                            "objective": "Valider API",
                            "department_slug": "development",
                            "assigned_agent_slug": "moussa",
                            "expected_result": "Tests verts",
                            "depends_on_indices": [],
                            "selected_skill_slugs": ["WebDev_API_agy"],
                        }
                    ],
                }
            ],
        },
        by_slug={"WebDev_API_agy": cand},
        is_simulated=False,
        provider="antigravity",
        model="gemini-4-hydrogen-low",
        usage_dict={"total_tokens": 100},
        external_conversation_id="ext-1",
    )
    assert res.model_name == "gemini-4-hydrogen-low"
    assert len(res.proposed_missions) == 1
    assert len(res.proposed_missions[0].subtasks) == 1
    assert [s.slug for s in res.proposed_missions[0].selected_skills] == ["WebDev_API_agy"]
    assert [s.slug for s in res.proposed_missions[0].subtasks[0].selected_skills] == [
        "WebDev_API_agy"
    ]
    assert any("Unapproved_Fake_agy" in g for g in res.skill_gaps)


@pytest.mark.asyncio
async def test_phase4_finalization_topological_approve_subtask_skills_budget_and_cleanup(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify topological approval, subtask skill projection, budget guard, and cleanup."""
    from app.modules.orchestration.awa_planner import topological_order_drafts
    from app.modules.orchestration.planner import PlannedMissionDraft, SelectedApprovedSkillRef

    # 1. Verify AntigravityGatewayAdapter cleans up ephemeral workspace root in finally
    ws_manager = MissionWorkspaceManager(tmp_path / "ephemeral_ws")

    async def failing_exec(*_argv: str, **_kwargs: Any) -> _FakeProc:
        return _FakeProc([], [b"Terminal sandbox unavailable\n"], rc=1)

    rt_adapter = AntigravityRuntimeAdapter(
        workspaces_root=tmp_path / "ephemeral_ws",
        subprocess_exec=failing_exec,
        require_existing_binary=False,
    )
    gw = AntigravityGatewayAdapter(
        runtime=rt_adapter,
        workspace_manager=ws_manager,
        allow_real_calls=True,
    )
    with pytest.raises(GatewayUnavailableError):
        await gw.generate_structured(
            GatewayRequest(
                provider="antigravity",
                model="gemini-4-hydrogen-low",
                system_prompt="Awa",
                messages=[GatewayMessage(role="user", content="Plan test")],
                retry_attempts=0,
            )
        )
    # Ephemeral mission workspace directory must be cleaned up automatically
    awa_ws_root = tmp_path / "ephemeral_ws" / "awa"
    remaining_dirs = list(awa_ws_root.iterdir()) if awa_ws_root.exists() else []
    assert remaining_dirs == []

    # 2. Verify AntigravityRuntimeAdapter bounds tracked terminal sessions
    for _ in range(105):
        sid = uuid.uuid4()
        from app.schemas.runtime import RuntimeExecutionResult, RuntimeIdentity

        ws_d = (tmp_path / "ephemeral_ws" / "awa" / str(sid))
        (ws_d / "work").mkdir(parents=True, exist_ok=True)
        rt_req = RuntimeInstructionRequest(
            session_id=sid,
            prompt="hello",
            agent_slug="awa",
            workspace_path=ws_d,
            model_name="gemini-4-hydrogen-low",
        )
        h = await rt_adapter.start_session(rt_req)
        tracked = rt_adapter._sessions[h.session_id]
        tracked.status = "completed"
        if tracked.result_future and not tracked.result_future.done():
            tracked.result_future.set_result(
                RuntimeExecutionResult(
                    session_id=sid,
                    identity=RuntimeIdentity(
                        runtime_name="Google Antigravity CLI",
                        adapter_kind="antigravity_cli",
                        binary_path=str(AUTHORIZED_ANTIGRAVITY_BINARY),
                        is_simulated=False,
                    ),
                    status="completed",
                )
            )
    assert len(rt_adapter._sessions) <= 101

    # 3. Verify topological_order_drafts & approve_draft with out-of-order dependencies
    q_root = tmp_path / "q_skills"
    ext_root = tmp_path / "ext_skills"
    q_dir, q_sha, q_inv = _seed_skill_dir(
        q_root, "WebDev_API_agy", "---\nname: WebDev_API_agy\ndescription: API\n---\n# API\n"
    )
    ext_dir, _, _ = _seed_skill_dir(
        ext_root, "WebDev_API_agy", "---\nname: WebDev_API_agy\ndescription: API\n---\n# API\n"
    )

    monkeypatch.setenv("SKILLS_QUARANTINE_ROOT", str(q_root))
    monkeypatch.setenv("NEXORA_WORKSPACES_ROOT", str(tmp_path / "mission_ws"))
    get_settings.cache_clear()

    async with get_session_factory()() as session:
        org = await OrganizationRepository(session).get_organization_by_slug("nexora")
        assert org is not None
        sk = (
            await session.execute(select(Skill).where(Skill.slug == "WebDev_API_agy"))
        ).scalar_one_or_none()
        if sk is None:
            sk = Skill(
                organization_id=org.id,
                slug="WebDev_API_agy",
                name="WebDev_API_agy",
                domain="development",
                category="Developpement-Web",
                description="API",
                source_path=str(ext_dir),
                quarantine_path=str(q_dir),
                sha256_digest=q_sha,
                source_modified_detected=False,
                status="APPROVED",
                risk_level="low",
                score_total=95,
                file_inventory=q_inv,
                compatible_departments=["development"],
                instructions_markdown="# API\n",
            )
            session.add(sk)
        else:
            sk.quarantine_path = str(q_dir)
            sk.sha256_digest = q_sha
            sk.source_modified_detected = False
            sk.status = "APPROVED"
            sk.file_inventory = q_inv
        await session.commit()
        await session.refresh(sk)
        approved_skill_id = sk.id

    # Out-of-order missions: ref_index=0 depends on ref_index=1!
    m1 = PlannedMissionDraft(
        ref_index=1,
        title="Backend API Fondation",
        description="API base",
        objective="Construire socle",
        department_slug="development",
        assigned_agent_slug="moussa",
        expected_result="API prête",
        expected_deliverables=["Code API"],
        acceptance_criteria=["Tests OK"],
        depends_on_indices=[],
    )
    m0 = PlannedMissionDraft(
        ref_index=0,
        title="Vidéo Démo Produit",
        description="Vidéo après API",
        objective="Produire teaser",
        department_slug="audiovisual",
        assigned_agent_slug="fatou",
        expected_result="MP4",
        expected_deliverables=["Teaser MP4"],
        acceptance_criteria=["CEO OK"],
        depends_on_indices=[1],
        subtasks=[
            PlannedMissionDraft(
                ref_index=0,
                title="Sous-tâche API Captures",
                description="Captures API",
                objective="Capturer endpoints",
                department_slug="development",
                assigned_agent_slug="moussa",
                expected_result="Captures PNG",
                expected_deliverables=["PNG"],
                acceptance_criteria=["Clair"],
                selected_skills=[
                    SelectedApprovedSkillRef(
                        skill_id=approved_skill_id,
                        slug="WebDev_API_agy",
                        name="WebDev_API_agy",
                        domain="development",
                        category="Developpement-Web",
                        score_total=95,
                        sha256_digest=q_sha,
                    )
                ],
            )
        ],
    )
    ordered = topological_order_drafts([m0, m1])
    assert [m.ref_index for m in ordered] == [1, 0]

    ceo_token = await _login_ceo(api_client, configured_test_env)
    ceo_headers = {"Authorization": f"Bearer {ceo_token}"}

    # Insert draft directly with out-of-order missions & approve via API
    from app.database.models.plan_draft import AwaPlanDraft
    from app.modules.orchestration.planner import AwaAnalysisResult

    async with get_session_factory()() as session:
        org = await OrganizationRepository(session).get_organization_by_slug("nexora")
        ceo_user = await UserRepository(session).get_by_email(configured_test_env["CEO_EMAIL"])
        assert org is not None and ceo_user is not None
        analysis = AwaAnalysisResult(
            planner_mode="antigravity_llm",
            ai_gateway_connected=True,
            provider_name="antigravity",
            model_name="gemini-4-hydrogen-low",
            request_assessment="valid",
            detected_intent="awa_plan:development+audiovisual",
            summary_reply="Plan hors-ordre test.",
            targeted_departments=["development", "audiovisual"],
            missing_information=[],
            sensitive_actions_detected=[],
            usage_stats={
                "input_tokens": 50,
                "output_tokens": 25,
                "total_tokens": 75,
                "estimated_cost_usd": 1.5,
            },
            selected_approved_skills=[],
            proposed_missions=[m0, m1],
        )
        draft = AwaPlanDraft(
            organization_id=org.id,
            created_by_user_id=ceo_user.id,
            title="Test Topologique + Subtask Skill",
            ceo_request="Créer API puis vidéo",
            conversation_context="",
            status="PENDING_CEO_APPROVAL",
            request_assessment="valid",
            planner_mode="antigravity_llm",
            provider_name="antigravity",
            model_name="gemini-4-hydrogen-low",
            usage_stats={
                "input_tokens": 50,
                "output_tokens": 25,
                "total_tokens": 75,
                "estimated_cost_usd": 1.5,
            },
            ai_gateway_connected=True,
            runtime_used="antigravity:gemini-4-hydrogen-low",
            tool_permission_policy="strict",
            auto_execution_enabled=False,
            confidence_score=0.95,
            overall_complexity="medium",
            analysis_payload=analysis.model_dump(mode="json"),
        )
        session.add(draft)
        await session.commit()
        draft_id = draft.id

    app_resp = await api_client.post(
        f"/api/v1/awa/drafts/{draft_id}/approve",
        headers=ceo_headers,
        json={"reason": "Validation topologique CEO", "project_skills_to_workspaces": True},
    )
    assert app_resp.status_code == 200
    app_data = app_resp.json()
    assert app_data["projected_skills_count"] == 1
    assert len(app_data["created_missions"]) == 3

    async with get_session_factory()() as session:
        created_ids = [uuid.UUID(m["id"]) for m in app_data["created_missions"]]
        deps = (
            await session.execute(
                select(MissionDependency).where(MissionDependency.mission_id.in_(created_ids))
            )
        ).scalars().all()
        assert len(deps) == 1
        sub_sel = (
            await session.execute(
                select(MissionSkillSelection).where(
                    MissionSkillSelection.skill_id == approved_skill_id,
                    MissionSkillSelection.mission_id.in_(created_ids),
                )
            )
        ).scalars().all()
        assert len(sub_sel) == 1

    # 4. Verify /api/v1/awa/llm/status exposes monthly_usage & budget guard blocks >= budget
    st_resp = await api_client.get("/api/v1/awa/llm/status", headers=ceo_headers)
    assert st_resp.status_code == 200
    st = st_resp.json()
    assert st["monthly_usage"]["total_tokens"] >= 75
    # Un coût inconnu n'est jamais présenté comme 0 USD
    assert st["monthly_usage"]["estimated_cost_usd"] is None or isinstance(
        st["monthly_usage"]["estimated_cost_usd"], float
    )
    assert st["monthly_usage"]["cost_status"] in {
        "unavailable",
        "partial",
        "no_usage",
        "local_free",
    }

    monkeypatch.setenv("AI_MONTHLY_BUDGET_USD", "1.0")
    get_settings.cache_clear()
    gw_ctrl = _ControlledConversationalGateway()
    live_app = api_client._transport.app  # type: ignore[attr-defined]
    live_app.dependency_overrides[get_awa_llm_gateway] = lambda: gw_ctrl
    try:
        budget_resp = await api_client.post(
            "/api/v1/awa/conversations",
            headers=ceo_headers,
            json={"title": "Test Budget Guard", "initial_message": "Créer une plateforme."},
        )
        # Budget USD actif sans tarification configurée pour antigravity -> refus (409)
        assert budget_resp.status_code == 409
    finally:
        live_app.dependency_overrides.clear()
        monkeypatch.setenv("AI_MONTHLY_BUDGET_USD", "0")
        get_settings.cache_clear()
