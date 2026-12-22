"""Phase 7.1–7.3 validation tests: Operational Readiness, Runtime, & Gemini AI Gateway.

All tests run strictly with controlled doubles (no real `agy -p`, no real LLM calls,
no real script execution, no paid Gemini API calls).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.event import EventOutbox
from app.database.models.organization import Organization
from app.database.session import get_session_factory
from app.modules.ai_gateway import (
    AntigravityGatewayAdapter,
    GatewayInvalidOutputError,
    GatewayMessage,
    GatewayNetworkError,
    GatewayRequest,
    GatewayTimeoutError,
    GatewayTokenLimitError,
    GatewayUnavailableError,
    extract_json_object,
)
from app.modules.events.event_manager import persist_event
from app.modules.events.outbox import OutboxService
from app.modules.runtime.antigravity_adapter import AntigravityRuntimeAdapter
from app.modules.runtime.fake_runtime import FakeAgentRuntime
from app.modules.runtime.lifecycle import ResourceLimits
from app.modules.runtime.port import AgentRuntimePort
from app.modules.runtime.runtime_manager import RuntimeManager
from app.modules.runtime.security import (
    AUTHORIZED_ANTIGRAVITY_BINARY,
    RuntimeSecurityError,
    build_sanitized_subprocess_env,
    validate_binary_path,
    validate_workspace_path,
)
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.schemas.runtime import (
    RuntimeEvent,
    RuntimeExecutionResult,
    RuntimeIdentity,
    RuntimeInstructionRequest,
    RuntimeSessionHandle,
    RuntimeSessionStatus,
    RuntimeUsageStats,
)


class _FakePipe:
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = list(lines)

    async def readline(self) -> bytes:
        if self._lines:
            return self._lines.pop(0)
        return b""


class _FakeSubprocess:
    def __init__(
        self, stdout_lines: list[bytes], stderr_lines: list[bytes] | None = None, rc: int = 0
    ) -> None:
        self.pid = 424242
        self.stdout = _FakePipe(stdout_lines)
        self.stderr = _FakePipe(stderr_lines or [])
        self.returncode: int | None = None
        self._rc = rc
        self.terminated = False
        self.killed = False

    async def wait(self) -> int:
        self.returncode = self._rc
        return self._rc

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True


class _ControlledRuntimeDouble(AgentRuntimePort):
    """Deterministic in-memory double for testing AI Gateway serialization & error paths."""

    def __init__(self, results: list[RuntimeExecutionResult], *, simulated: bool = False) -> None:
        self._results = list(results)
        self._simulated = simulated
        self.requests: list[RuntimeInstructionRequest] = []

    def identify(self) -> RuntimeIdentity:
        return RuntimeIdentity(
            runtime_name="Controlled Double",
            adapter_kind="fake_runtime" if self._simulated else "antigravity_cli",
            binary_path=None if self._simulated else str(AUTHORIZED_ANTIGRAVITY_BINARY),
            is_simulated=self._simulated,
            sandbox_required=True,
            tool_permission_required="strict",
        )

    async def start_session(self, request: RuntimeInstructionRequest) -> RuntimeSessionHandle:
        self.requests.append(request)
        return RuntimeSessionHandle(
            session_id=request.session_id,
            identity=self.identify(),
            status="pending",
            workspace_path=str(request.workspace_path),
        )

    async def stream_events(self, handle: RuntimeSessionHandle):
        yield RuntimeEvent(
            event_type="runtime.session_completed",
            session_id=handle.session_id,
            is_simulated=self._simulated,
            sequence=1,
        )

    async def interrupt_session(
        self, session_id: uuid.UUID, *, reason: str = "interrupted"
    ) -> bool:
        return True

    async def get_status(self, session_id: uuid.UUID) -> RuntimeSessionStatus:
        return "completed"

    async def get_result(self, session_id: uuid.UUID) -> RuntimeExecutionResult:
        res = self._results.pop(0)
        return res.model_copy(update={"session_id": session_id})


# ---------------------------------------------------------------------------
# 7.1 — Operational Readiness & Security
# ---------------------------------------------------------------------------


def test_phase7_1_subprocess_env_sanitization_and_workspace_containment(tmp_path: Path) -> None:
    dirty_env = {
        "PATH": "/usr/bin:/bin",
        "HOME": "/tmp/home",
        "LANG": "C.UTF-8",
        "JWT_SECRET_KEY": "super-secret-jwt",
        "DATABASE_URL": "postgresql+asyncpg://user:pass@localhost/db",
        "REDIS_URL": "redis://:redispass@localhost:6379/0",
        "GEMINI_API_KEY": "AIzaSySecretKeyForTest",
        "ANTHROPIC_API_KEY": "sk-ant-secret",
        "OPENAI_API_KEY": "sk-openai-secret",
        "CEO_INITIAL_PASSWORD": "SecretPassword123!",
        "CUSTOM_TOKEN": "tok-123",
    }
    clean = build_sanitized_subprocess_env(dirty_env)
    assert set(clean.keys()) == {"PATH", "HOME", "LANG"}

    root = tmp_path / "workspaces"
    root.mkdir()
    with pytest.raises(RuntimeSecurityError):
        validate_workspace_path(root, root)
    with pytest.raises(RuntimeSecurityError):
        validate_workspace_path(root / ".." / "escape", root)
    with pytest.raises(RuntimeSecurityError):
        validate_binary_path("/tmp/fake-agy")

    valid_ws = validate_workspace_path(root / "mission-1", root)
    assert valid_ws == (root / "mission-1").resolve()


@pytest.mark.asyncio
async def test_phase7_1_outbox_redacts_secret_in_last_error(api_client: AsyncClient) -> None:
    settings = get_settings()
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
            payload={"status": "check"},
        )
        outbox = (
            await session.execute(
                select(EventOutbox).order_by(EventOutbox.sequence_id.desc()).limit(1)
            )
        ).scalar_one()

        async def _failing_publisher(_channel: str, _msg: str) -> None:
            raise ConnectionError(
                "Failed to connect to redis://:MySecretPass@127.0.0.1:6380/0 token=abc123"
            )

        res = await OutboxService.process_batch(
            session, settings=settings, publisher_fn=_failing_publisher
        )
        assert res.retried >= 1
        assert outbox.last_error is not None
        assert "MySecretPass" not in outbox.last_error
        assert "abc123" not in outbox.last_error
        assert "***REDACTED***" in outbox.last_error
        await session.rollback()


# ---------------------------------------------------------------------------
# 7.2 — Antigravity Runtime (Controlled Doubles)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase7_2_antigravity_adapter_with_controlled_double(tmp_path: Path) -> None:
    ws_root = tmp_path / "ws"
    ws_root.mkdir()
    ws_manager = MissionWorkspaceManager(ws_root)
    ws = ws_manager.prepare_workspace(
        mission_id=uuid.uuid4(),
        agent_slug="awa",
        agent_instructions="Test",
        mission_context={"mode": "smoke"},
    )

    ndjson_lines = [
        (
            json.dumps(
                {
                    "event": "init",
                    "conversation_id": "ext-smoke-1",
                    "init": {"permission_mode": "strict"},
                }
            )
            + "\n"
        ).encode(),
        (
            json.dumps(
                {
                    "event": "result",
                    "conversation_id": "ext-smoke-1",
                    "result": {
                        "status": "SUCCESS",
                        "response": json.dumps({"ok": True, "summary": "Smoke test ok"}),
                        "usage": {"input_tokens": 120, "output_tokens": 45, "total_tokens": 165},
                    },
                }
            )
            + "\n"
        ).encode(),
    ]
    captured_argv: list[str] = []

    async def _fake_exec(*argv: str, **_kwargs: Any) -> _FakeSubprocess:
        captured_argv.extend(argv)
        return _FakeSubprocess(ndjson_lines, rc=0)

    adapter = AntigravityRuntimeAdapter(
        workspaces_root=ws_root,
        max_concurrent_sessions=2,
        subprocess_exec=_fake_exec,
        require_existing_binary=False,
        resource_limits=ResourceLimits(max_duration_seconds=30, max_memory_mb=256),
    )
    req = RuntimeInstructionRequest(
        prompt="Run controlled smoke test",
        agent_slug="awa",
        workspace_path=ws.root_dir,
        model_name="gemini-4-hydrogen-low",
        effort="low",
        timeout_seconds=30,
    )
    result = await adapter.run(req)
    assert result.status == "completed"
    assert result.external_session_id == "ext-smoke-1"
    assert result.usage.total_tokens == 165
    assert "--sandbox" in captured_argv
    assert "--no-server" in captured_argv
    assert "--model" in captured_argv
    assert "gemini-4-hydrogen-low" in captured_argv
    assert "--effort" in captured_argv
    assert "low" in captured_argv


@pytest.mark.asyncio
async def test_phase7_2_runtime_manager_blocks_real_execution_when_disabled(
    api_client: AsyncClient, tmp_path: Path
) -> None:
    settings = get_settings().model_copy(
        update={
            "ANTIGRAVITY_RUNTIME_ENABLED": False,
            "NEXORA_WORKSPACES_ROOT": str(tmp_path / "rt_ws"),
        }
    )
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        rm = RuntimeManager(session=session, settings=settings)
        ctx = await rm.prepare_session(
            organization_id=org.id,
            agent_slug="awa",
            is_simulated=False,
        )
        with pytest.raises(RuntimeSecurityError, match="ANTIGRAVITY_RUNTIME_ENABLED=false"):
            await rm.validate_session(ctx.session_record.id)
        await session.rollback()


# ---------------------------------------------------------------------------
# 7.3 — Gemini Integration & AI Gateway
# ---------------------------------------------------------------------------


def test_phase7_3_target_gemini_configuration_and_json_extraction() -> None:
    settings = get_settings()
    assert settings.AWA_PLANNER_PROVIDER == "antigravity"
    assert settings.AWA_PLANNER_MODEL == "gemini-4-hydrogen-low"
    assert settings.AWA_PLANNER_EFFORT == "low"
    assert settings.ANTIGRAVITY_PLANNING_ENABLED is False
    assert settings.ANTIGRAVITY_RUNTIME_ENABLED is False
    assert settings.SKILLS_ALLOW_SCRIPT_EXECUTION is False

    assert extract_json_object('{"a": 1}') == {"a": 1}
    assert extract_json_object("```json\n{\"b\": 2}\n```") == {"b": 2}
    with pytest.raises(GatewayInvalidOutputError):
        extract_json_object("not valid json at all")


@pytest.mark.asyncio
async def test_phase7_3_gateway_no_real_call_and_no_fallback(tmp_path: Path) -> None:
    ws_manager = MissionWorkspaceManager(tmp_path / "gw_ws")
    non_sim_double = _ControlledRuntimeDouble([], simulated=False)
    adapter = AntigravityGatewayAdapter(
        runtime=non_sim_double,
        workspace_manager=ws_manager,
        allow_real_calls=False,
        settings=get_settings(),
    )
    req = GatewayRequest(
        provider="antigravity",
        model="gemini-4-hydrogen-low",
        effort="low",
        system_prompt="You are Awa.",
        messages=[GatewayMessage(role="user", content="Planifier un audit.")],
    )
    with pytest.raises(GatewayUnavailableError, match="ANTIGRAVITY_PLANNING_ENABLED=false"):
        await adapter.generate_structured(req)
    assert len(non_sim_double.requests) == 0


@pytest.mark.asyncio
async def test_phase7_3_gateway_retries_invalid_json_and_maps_provider_errors(
    tmp_path: Path,
) -> None:
    ws_manager = MissionWorkspaceManager(tmp_path / "gw_ws2")

    sim_identity = RuntimeIdentity(
        runtime_name="Controlled Double",
        adapter_kind="fake_runtime",
        is_simulated=True,
    )
    # 1. Invalid JSON on first attempt -> retries with repair hint -> succeeds on 2nd
    rt_retry = _ControlledRuntimeDouble(
        [
            RuntimeExecutionResult(
                session_id=uuid.uuid4(),
                identity=sim_identity,
                status="completed",
                is_simulated=True,
                response_text="malformed output",
            ),
            RuntimeExecutionResult(
                session_id=uuid.uuid4(),
                identity=sim_identity,
                status="completed",
                is_simulated=True,
                response_text='{"response_type": "plan", "summary": "Valid JSON"}',
                usage=RuntimeUsageStats(input_tokens=100, output_tokens=50, total_tokens=150),
            ),
        ],
        simulated=True,
    )
    adapter_ok = AntigravityGatewayAdapter(
        runtime=rt_retry,
        workspace_manager=ws_manager,
        allow_real_calls=False,
        settings=get_settings(),
    )
    resp = await adapter_ok.generate_structured(
        GatewayRequest(
            provider="antigravity",
            model="gemini-4-hydrogen-low",
            effort="low",
            system_prompt="You are Awa.",
            messages=[GatewayMessage(role="user", content="Test")],
            retry_attempts=1,
        )
    )
    assert resp.structured_output["summary"] == "Valid JSON"
    assert resp.attempts_used == 2
    assert resp.usage.total_tokens == 150

    # 2. Provider error mappings (timeout, token limit, network/429)
    error_cases = [
        ("timed_out", "RUNTIME_TIMEOUT", "timeout", GatewayTimeoutError),
        ("failed", "OUTPUT_LIMIT_EXCEEDED", "token limit exceeded", GatewayTokenLimitError),
        ("failed", "HTTP_429", "429 rate limit", GatewayNetworkError),
    ]
    for status_val, err_code, err_msg, expected_exc in error_cases:
        rt_err = _ControlledRuntimeDouble(
            [
                RuntimeExecutionResult(
                    session_id=uuid.uuid4(),
                    identity=sim_identity,
                    status=status_val,  # type: ignore[arg-type]
                    is_simulated=True,
                    error_code=err_code,
                    error_message=err_msg,
                )
            ],
            simulated=True,
        )
        adapter_err = AntigravityGatewayAdapter(
            runtime=rt_err,
            workspace_manager=ws_manager,
            allow_real_calls=False,
            settings=get_settings(),
        )
        with pytest.raises(expected_exc):
            await adapter_err.generate_structured(
                GatewayRequest(
                    provider="antigravity",
                    model="gemini-4-hydrogen-low",
                    effort="low",
                    system_prompt="You are Awa.",
                    messages=[GatewayMessage(role="user", content="Test")],
                    retry_attempts=0,
                )
            )


@pytest.mark.asyncio
async def test_phase7_3_fake_runtime_smoke_session(tmp_path: Path) -> None:
    ws_manager = MissionWorkspaceManager(tmp_path / "fake_ws")
    ws = ws_manager.prepare_workspace(
        mission_id=uuid.uuid4(),
        agent_slug="awa",
        agent_instructions="Smoke",
        mission_context={"smoke": True},
    )
    fake_rt = FakeAgentRuntime(workspaces_root=tmp_path / "fake_ws")
    assert fake_rt.identify().is_simulated is True
    res = await fake_rt.run(
        RuntimeInstructionRequest(
            prompt="Smoke check",
            agent_slug="awa",
            workspace_path=ws.root_dir,
        )
    )
    assert res.status == "completed"
    assert res.is_simulated is True
