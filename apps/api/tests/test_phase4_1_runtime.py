from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

import pytest
import redis.asyncio as aioredis
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password
from app.database.models.audit_log import AuditLog
from app.database.models.event import EventRecord
from app.database.models.mission import MissionLog
from app.database.models.runtime_session import RuntimeSession
from app.database.session import get_session_factory
from app.modules.events.event_manager import EVENTS_CHANNEL
from app.modules.runtime.antigravity_adapter import AntigravityRuntimeAdapter
from app.modules.runtime.fake_runtime import FakeAgentRuntime
from app.modules.runtime.ndjson_parser import AntigravityNdjsonParser
from app.modules.runtime.security import (
    AUTHORIZED_ANTIGRAVITY_BINARY,
    RuntimeSecurityError,
    build_antigravity_cli_args,
    build_sanitized_subprocess_env,
    validate_binary_path,
)
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.repositories.user_repository import UserRepository
from app.schemas.runtime import RuntimeInstructionRequest
from app.services.runtime_service import RuntimeService


class _FakePipe:
    def __init__(self, lines: list[bytes], delay: float = 0.0, block_forever: bool = False) -> None:
        self._lines = list(lines)
        self._delay = delay
        self._block_forever = block_forever
        self._closed = False
        self._close_event = asyncio.Event()

    def close(self) -> None:
        self._closed = True
        self._close_event.set()

    async def readline(self) -> bytes:
        if self._closed:
            return b""
        if self._lines:
            if self._delay > 0:
                await asyncio.sleep(self._delay)
            return self._lines.pop(0)
        if self._block_forever:
            await self._close_event.wait()
        return b""


class _FakeProcess:
    def __init__(
        self,
        *,
        stdout_lines: list[bytes],
        stderr_lines: list[bytes] | None = None,
        returncode: int = 0,
        line_delay: float = 0.0,
        block_after_lines: bool = False,
    ) -> None:
        self.stdout = _FakePipe(
            stdout_lines, delay=line_delay, block_forever=block_after_lines
        )
        self.stderr = _FakePipe(stderr_lines or [])
        self.returncode: int | None = None
        self._final_code = returncode
        self.pid = -1
        self.terminated = False
        self.killed = False

    def terminate(self) -> None:
        self.terminated = True
        self.stdout.close()
        self.stderr.close()
        self.returncode = -15

    def kill(self) -> None:
        self.killed = True
        self.stdout.close()
        self.stderr.close()
        self.returncode = -9

    async def wait(self) -> int:
        if self.returncode is None:
            self.returncode = self._final_code
        return self.returncode


def test_runtime_contracts_and_security_guards(tmp_path: Path) -> None:
    ws_root = tmp_path / "workspaces"
    ws_path = ws_root / str(uuid.uuid4())

    # Reject unsandboxed execution
    with pytest.raises(ValidationError):
        RuntimeInstructionRequest(prompt="Test", workspace_path=ws_path, sandbox_enabled=False)

    # Reject non-strict tool permission
    with pytest.raises(ValidationError):
        RuntimeInstructionRequest(
            prompt="Test", workspace_path=ws_path, tool_permission="always-proceed"  # type: ignore[arg-type]
        )

    # Reject plan mode + disable_slash_commands conflict
    with pytest.raises(ValidationError):
        RuntimeInstructionRequest(
            prompt="Test", workspace_path=ws_path, use_plan_mode=True, disable_slash_commands=True
        )

    # Reject arbitrary CLI flags
    with pytest.raises(ValidationError):
        RuntimeInstructionRequest(
            prompt="Test",
            workspace_path=ws_path,
            extra_cli_flags=["--dangerously-skip-permissions"],
        )

    # Reject disabled Phase 2 specialists
    with pytest.raises(ValidationError):
        RuntimeInstructionRequest(
            prompt="Test",
            workspace_path=ws_path,
            agent_slug="backend_engineer",  # type: ignore[arg-type]
        )

    # Reject unauthorized binary path
    with pytest.raises(RuntimeSecurityError):
        validate_binary_path("/home/an0nymcoder/.local/bin/agy")

    with pytest.raises(ValidationError):
        Settings(
            DATABASE_URL="postgresql+asyncpg://u:p@127.0.0.1:5442/db",
            REDIS_URL="redis://127.0.0.1:6380/0",
            JWT_SECRET_KEY="x" * 32,
            CEO_EMAIL="ceo@nexora.dev",
            CEO_INITIAL_PASSWORD="Strong-Password-123!",
            ANTIGRAVITY_BINARY_PATH="/tmp/evil-agy",
        )

    # Verify CLI argv construction never uses dangerous flags and keeps prompt isolated
    req = RuntimeInstructionRequest(
        prompt="Analyser besoin --dangerously-skip-permissions",
        workspace_path=ws_path,
        timeout_seconds=45,
    )
    argv = build_antigravity_cli_args(
        binary_path=AUTHORIZED_ANTIGRAVITY_BINARY,
        request=req,
        workspaces_root=ws_root,
    )
    assert argv[0] == "/usr/local/libexec/agy/agy"
    assert "--sandbox" in argv
    assert "--no-server" in argv
    assert "--disable-slash-commands" in argv
    assert "--dangerously-skip-permissions" not in argv[:2] + argv[3:]
    settings_idx = argv.index("--settings") + 1
    assert json.loads(argv[settings_idx])["toolPermission"] == "strict"

    # Strip NEXORA backend secrets from subprocess env
    env = build_sanitized_subprocess_env(
        {
            "HOME": "/home/an0nymcoder",
            "PATH": "/usr/bin",
            "JWT_SECRET_KEY": "super-secret",
            "DATABASE_URL": "postgresql+asyncpg://secret",
            "CEO_INITIAL_PASSWORD": "secret",
            "GEMINI_API_KEY": "secret",
        }
    )
    assert env == {"HOME": "/home/an0nymcoder", "PATH": "/usr/bin"}


def test_ndjson_parser_handles_valid_malformed_and_violations() -> None:
    sid = uuid.uuid4()
    parser = AntigravityNdjsonParser(session_id=sid, is_simulated=False)

    evts = parser.parse_line(
        json.dumps(
            {"event": "init", "conversation_id": "conv-1", "init": {"permission_mode": "strict"}}
        )
    )
    assert len(evts) == 1
    assert evts[0].event_type == "runtime.session_started"
    assert evts[0].external_session_id == "conv-1"
    assert evts[0].observed_permission_mode == "strict"

    evts = parser.parse_line(
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_type": "tool_use",
                    "data": {"tool_call_id": "c1", "name": "view_file"},
                },
            }
        )
    )
    assert evts[0].event_type == "runtime.tool_requested"
    assert evts[0].tool_name == "view_file"

    evts = parser.parse_line(
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_type": "permission_request",
                    "data": {"request_id": "p1", "permission_resource": "command(ls)"},
                },
            }
        )
    )
    assert evts[0].event_type == "runtime.permission_required"
    assert evts[0].permission_resource == "command(ls)"

    bad = parser.parse_line("{not-json")
    assert bad[0].event_type == "runtime.error"
    assert bad[0].error_code == "MALFORMED_NDJSON"

    violation = parser.parse_line(
        json.dumps({"event": "init", "init": {"permission_mode": "always-proceed"}})
    )
    assert violation[-1].event_type == "runtime.error"
    assert violation[-1].error_code == "PERMISSION_MODE_VIOLATION"


def test_isolated_workspace_manager_blocks_escapes(tmp_path: Path) -> None:
    root = tmp_path / "workspaces"
    mgr = MissionWorkspaceManager(root)
    mission_id = uuid.uuid4()
    ws = mgr.prepare_workspace(
        mission_id=mission_id,
        agent_slug="awa",
        agent_instructions="Instructions Awa",
        mission_context={"objective": "Cadrer Phase 4"},
        approved_skill_names=[],
    )
    assert ws.work_dir.is_dir()
    assert (ws.context_dir / "mission_context.json").exists()
    assert (ws.instructions_dir / "agent_instructions.md").exists()
    assert ws.skills_dir.is_dir()
    assert ws.deliverables_dir.is_dir()
    assert ws.logs_dir.is_dir()

    (ws.deliverables_dir / "summary.md").write_text("ok", encoding="utf-8")
    assert mgr.list_deliverables(ws) == ["deliverables/summary.md"]

    with pytest.raises(RuntimeSecurityError):
        mgr.resolve_safe_file(ws, "../../etc/passwd")

    with pytest.raises(RuntimeSecurityError):
        mgr.prepare_workspace(
            mission_id=mission_id,
            agent_slug="../escape",
            agent_instructions="bad",
            mission_context={},
        )


@pytest.mark.asyncio
async def test_antigravity_adapter_mocked_subprocess_lifecycle_and_guards(tmp_path: Path) -> None:
    root = tmp_path / "workspaces"
    mgr = MissionWorkspaceManager(root)
    mission_id = uuid.uuid4()
    ws = mgr.prepare_workspace(
        mission_id=mission_id,
        agent_slug="awa",
        agent_instructions="Test",
        mission_context={},
    )

    captured_calls: list[dict[str, Any]] = []

    async def ok_exec(*argv: str, **kwargs: Any) -> _FakeProcess:
        captured_calls.append({"argv": list(argv), "kwargs": kwargs})
        return _FakeProcess(
            stdout_lines=[
                (
                    json.dumps(
                        {
                            "event": "init",
                            "conversation_id": "agy-conv-123",
                            "init": {"permission_mode": "strict"},
                        }
                    )
                    + "\n"
                ).encode(),
                (
                    json.dumps(
                        {
                            "event": "step_update",
                            "step_update": {
                                "step_type": "agent_response",
                                "text_delta": "PLAN_READY",
                            },
                        }
                    )
                    + "\n"
                ).encode(),
                (
                    json.dumps(
                        {
                            "event": "result",
                            "result": {
                                "conversation_id": "agy-conv-123",
                                "status": "SUCCESS",
                                "response": "PLAN_READY\n",
                                "usage": {
                                    "input_tokens": 10,
                                    "output_tokens": 2,
                                    "total_tokens": 12,
                                },
                            },
                        }
                    )
                    + "\n"
                ).encode(),
            ]
        )

    adapter = AntigravityRuntimeAdapter(
        workspaces_root=root,
        subprocess_exec=ok_exec,
        require_existing_binary=False,
    )
    req = RuntimeInstructionRequest(prompt="Analyser demande", workspace_path=ws.root_dir)
    res = await adapter.run(req)
    assert res.status == "completed"
    assert res.response_text == "PLAN_READY"
    assert res.observed_permission_mode == "strict"
    assert res.external_session_id == "agy-conv-123"
    assert res.is_simulated is False
    assert "JWT_SECRET_KEY" not in captured_calls[0]["kwargs"]["env"]

    # Always-proceed rejection terminates child immediately
    proc_holder: list[_FakeProcess] = []

    async def always_proceed_exec(*_argv: str, **_kwargs: Any) -> _FakeProcess:
        proc = _FakeProcess(
            stdout_lines=[
                (
                    json.dumps({"event": "init", "init": {"permission_mode": "always-proceed"}})
                    + "\n"
                ).encode()
            ]
        )
        proc_holder.append(proc)
        return proc

    bad_adapter = AntigravityRuntimeAdapter(
        workspaces_root=root,
        subprocess_exec=always_proceed_exec,
        require_existing_binary=False,
    )
    bad_res = await bad_adapter.run(
        RuntimeInstructionRequest(prompt="Test", workspace_path=ws.root_dir)
    )
    assert bad_res.status == "failed"
    assert bad_res.error_code == "PERMISSION_MODE_VIOLATION"
    assert proc_holder[0].terminated is True

    # Sandbox unavailable stderr triggers hard fail
    async def sandbox_fail_exec(*_argv: str, **_kwargs: Any) -> _FakeProcess:
        return _FakeProcess(
            stdout_lines=[],
            stderr_lines=[b"W1218 store.go:34] Terminal sandbox unavailable: AppArmor restricts\n"],
            returncode=0,
        )

    sb_adapter = AntigravityRuntimeAdapter(
        workspaces_root=root,
        subprocess_exec=sandbox_fail_exec,
        require_existing_binary=False,
    )
    sb_res = await sb_adapter.run(
        RuntimeInstructionRequest(prompt="Test", workspace_path=ws.root_dir)
    )
    assert sb_res.status == "failed"
    assert sb_res.error_code == "SANDBOX_UNAVAILABLE"
    assert sb_res.sandbox_enforced is False

    # Process interruption terminates subprocess cleanly
    async def hanging_exec(*_argv: str, **_kwargs: Any) -> _FakeProcess:
        return _FakeProcess(
            stdout_lines=[
                (
                    json.dumps({"event": "init", "init": {"permission_mode": "strict"}}) + "\n"
                ).encode()
            ],
            block_after_lines=True,
        )

    int_adapter = AntigravityRuntimeAdapter(
        workspaces_root=root,
        subprocess_exec=hanging_exec,
        require_existing_binary=False,
    )
    int_req = RuntimeInstructionRequest(prompt="Long", workspace_path=ws.root_dir)
    handle = await int_adapter.start_session(int_req)

    async def _interrupt_soon() -> None:
        await asyncio.sleep(0.05)
        await int_adapter.interrupt_session(handle.session_id, reason="ceo_cancelled")

    killer = asyncio.create_task(_interrupt_soon())
    async for _ in int_adapter.stream_events(handle):
        pass
    await killer
    int_res = await int_adapter.get_result(handle.session_id)
    assert int_res.status == "interrupted"

    # Output limit exceeded triggers immediate termination
    oversized = ("x" * 5000).encode() + b"\n"

    async def noisy_exec(*_argv: str, **_kwargs: Any) -> _FakeProcess:
        return _FakeProcess(stdout_lines=[oversized])

    noisy_adapter = AntigravityRuntimeAdapter(
        workspaces_root=root,
        subprocess_exec=noisy_exec,
        require_existing_binary=False,
    )
    noisy_res = await noisy_adapter.run(
        RuntimeInstructionRequest(
            prompt="Noisy",
            workspace_path=ws.root_dir,
            max_output_bytes=4096,
        )
    )
    assert noisy_res.status == "failed"
    assert noisy_res.error_code == "OUTPUT_LIMIT_EXCEEDED"

    # Timeout triggers timed_out and terminates subprocess
    async def slow_exec(*_argv: str, **_kwargs: Any) -> _FakeProcess:
        return _FakeProcess(stdout_lines=[], block_after_lines=True)

    slow_adapter = AntigravityRuntimeAdapter(
        workspaces_root=root,
        subprocess_exec=slow_exec,
        require_existing_binary=False,
    )
    slow_req = RuntimeInstructionRequest(
        prompt="Slow",
        workspace_path=ws.root_dir,
        timeout_seconds=5,
    )
    slow_handle = await slow_adapter.start_session(slow_req)
    tracked_slow = slow_adapter._sessions[slow_req.session_id]
    tracked_slow.request = slow_req.model_copy(update={"timeout_seconds": 0})  # type: ignore[arg-type]
    async for _ in slow_adapter.stream_events(slow_handle):
        pass
    slow_res = await slow_adapter.get_result(slow_handle.session_id)
    assert slow_res.status == "timed_out"
    assert slow_res.error_code == "RUNTIME_TIMEOUT"


@pytest.mark.asyncio
async def test_fake_runtime_scenarios(tmp_path: Path) -> None:
    root = tmp_path / "workspaces"
    ws = MissionWorkspaceManager(root).prepare_workspace(
        mission_id=uuid.uuid4(),
        agent_slug="awa",
        agent_instructions="Instructions",
        mission_context={},
    )
    fake = FakeAgentRuntime(workspaces_root=root)
    assert fake.identify().is_simulated is True

    for scenario, expected_status, expected_err in [
        ("success", "completed", None),
        ("tool_and_permission", "waiting_permission", None),
        ("error", "failed", "SIMULATED_RUNTIME_ERROR"),
        ("timeout", "timed_out", "RUNTIME_TIMEOUT"),
        ("interrupted", "interrupted", "INTERRUPTED"),
        ("malformed_ndjson", "failed", "MALFORMED_STREAM"),
        ("always_proceed_violation", "failed", "PERMISSION_MODE_VIOLATION"),
        ("sandbox_unavailable", "failed", "SANDBOX_UNAVAILABLE"),
    ]:
        req = RuntimeInstructionRequest(prompt=f"Scenario {scenario}", workspace_path=ws.root_dir)
        fake.set_scenario(req.session_id, scenario)  # type: ignore[arg-type]
        res = await fake.run(req)
        assert res.is_simulated is True
        assert res.status == expected_status
        assert res.error_code == expected_err


@pytest.mark.asyncio
async def test_runtime_persistence_sse_and_awa_mission_compatibility(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
    tmp_path: Path,
) -> None:
    # Unauthenticated access rejected
    assert (await api_client.get("/api/v1/runtime/status")).status_code == 401

    login = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": configured_test_env["CEO_EMAIL"],
            "password": configured_test_env["CEO_INITIAL_PASSWORD"],
        },
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # AI agent role must remain denied on governance runtime endpoints
    factory = get_session_factory()
    async with factory() as session:
        user_repo = UserRepository(session)
        existing_ai = await user_repo.get_by_email("ai-runtime-probe@nexora.dev")
        if existing_ai is None:
            ai_user = await user_repo.create(
                email="ai-runtime-probe@nexora.dev",
                full_name="AI Agent Probe",
                password_hash=hash_password("AI-Probe-Password-123!"),
                role="ai_agent",
            )
            await session.commit()
        else:
            ai_user = existing_ai
    ai_token, _, _ = create_access_token(
        subject=str(ai_user.id),
        email=ai_user.email,
        role="ai_agent",
        settings=get_settings(),
    )
    assert (
        await api_client.get(
            "/api/v1/runtime/status",
            headers={"Authorization": f"Bearer {ai_token}"},
        )
    ).status_code == 403

    status_resp = await api_client.get("/api/v1/runtime/status", headers=headers)
    assert status_resp.status_code == 200
    assert status_resp.json()["configured_binary_path"] == "/usr/local/libexec/agy/agy"
    assert status_resp.json()["required_tool_permission"] == "strict"

    # Phase 3 compatibility: create conversation & dispatch mission via AwaService/MissionService
    conv_resp = await api_client.post(
        "/api/v1/conversations",
        headers=headers,
        json={
            "title": "Test Compat Phase 4.1",
            "initial_message": "Construire une API FastAPI pour suivre les projets.",
        },
    )
    assert conv_resp.status_code == 201
    conv_data = conv_resp.json()
    conv_id = uuid.UUID(conv_data["conversation"]["id"])
    awa_msg_id = conv_data["messages"][1]["id"]

    dispatch_resp = await api_client.post(
        f"/api/v1/conversations/{conv_id}/dispatch-plan",
        headers=headers,
        json={"message_id": awa_msg_id},
    )
    assert dispatch_resp.status_code == 201
    mission_id = uuid.UUID(dispatch_resp.json()[0]["id"])

    # Prepare Redis Pub/Sub subscriber to verify SSE event broadcast
    redis_client = aioredis.from_url(configured_test_env["REDIS_URL"], decode_responses=True)
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(EVENTS_CHANNEL)

    ws_root = tmp_path / "nexora_ws"
    fake_runtime = FakeAgentRuntime(workspaces_root=ws_root)
    settings = Settings(NEXORA_WORKSPACES_ROOT=str(ws_root))

    async with factory() as session:
        user_repo = UserRepository(session)
        ceo = await user_repo.get_by_email(configured_test_env["CEO_EMAIL"])
        assert ceo is not None

        service = RuntimeService(session=session, settings=settings, runtime=fake_runtime)
        ws = await service.prepare_workspace_for_mission(mission_id=mission_id)
        req = RuntimeInstructionRequest(
            prompt="Préparer le cadrage simulé",
            agent_slug="awa",
            mission_id=mission_id,
            conversation_id=conv_id,
            workspace_path=ws.root_dir,
        )
        result = await service.execute_session(request=req, actor=ceo)
        assert result.status == "completed"
        assert result.is_simulated is True

    published_types: list[str] = []
    for _ in range(10):
        msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
        if msg is None:
            continue
        data = json.loads(msg["data"])
        if data.get("aggregate_id") == str(req.session_id):
            published_types.append(data["type"])

    await pubsub.unsubscribe(EVENTS_CHANNEL)
    await pubsub.aclose()
    await redis_client.aclose()

    assert "runtime.session_started" in published_types
    assert "runtime.progress" in published_types
    assert "runtime.session_completed" in published_types

    # Verify PostgreSQL persistence (runtime_sessions, events, mission_logs, audit_logs)
    async with factory() as session:
        rt_row = (
            await session.execute(select(RuntimeSession).where(RuntimeSession.id == req.session_id))
        ).scalar_one_or_none()
        assert rt_row is not None
        assert rt_row.is_simulated is True
        assert rt_row.status == "completed"

        evts = (
            await session.execute(
                select(EventRecord).where(EventRecord.aggregate_id == str(req.session_id))
            )
        ).scalars().all()
        assert len(evts) >= 3

        m_logs = (
            await session.execute(
                select(MissionLog).where(
                    MissionLog.mission_id == mission_id,
                    MissionLog.entry_type == "runtime_trace",
                )
            )
        ).scalars().all()
        assert len(m_logs) == 1

        audits = (
            await session.execute(
                select(AuditLog).where(AuditLog.target_id == str(req.session_id))
            )
        ).scalars().all()
        assert len(audits) == 1

    # Verify GET /api/v1/runtime/sessions endpoint returns the persisted session
    sessions_resp = await api_client.get(
        f"/api/v1/runtime/sessions?mission_id={mission_id}",
        headers=headers,
    )
    assert sessions_resp.status_code == 200
    assert len(sessions_resp.json()) == 1
    assert sessions_resp.json()[0]["id"] == str(req.session_id)
