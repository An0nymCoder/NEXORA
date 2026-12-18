from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from app.modules.runtime.ndjson_parser import AntigravityNdjsonParser
from app.modules.runtime.port import AgentRuntimePort
from app.modules.runtime.security import validate_workspace_path
from app.schemas.runtime import (
    RuntimeEvent,
    RuntimeExecutionResult,
    RuntimeIdentity,
    RuntimeInstructionRequest,
    RuntimeSessionHandle,
    RuntimeSessionStatus,
    RuntimeUsageStats,
)

FakeScenario = Literal[
    "success",
    "tool_and_permission",
    "error",
    "timeout",
    "interrupted",
    "malformed_ndjson",
    "always_proceed_violation",
    "sandbox_unavailable",
]


@dataclass
class _FakeTrackedSession:
    request: RuntimeInstructionRequest
    handle: RuntimeSessionHandle
    scenario: FakeScenario
    parser: AntigravityNdjsonParser
    status: RuntimeSessionStatus = "pending"
    interrupted: bool = False
    interrupt_reason: str | None = None
    events: list[RuntimeEvent] = field(default_factory=list)
    response_chunks: list[str] = field(default_factory=list)
    tool_requests: list[dict[str, Any]] = field(default_factory=list)
    permission_requests: list[dict[str, Any]] = field(default_factory=list)
    observed_permission_mode: str | None = None
    usage: RuntimeUsageStats = field(default_factory=RuntimeUsageStats)
    error_code: str | None = None
    error_message: str | None = None
    result_future: asyncio.Future[RuntimeExecutionResult] | None = None
    started_monotonic: float = field(default_factory=time.monotonic)


class FakeAgentRuntime(AgentRuntimePort):
    """Deterministic zero-quota fake runtime emitting authentic stream-json NDJSON events."""

    def __init__(
        self,
        *,
        workspaces_root: Path,
        default_scenario: FakeScenario = "success",
        step_delay_seconds: float = 0.0,
    ) -> None:
        self.workspaces_root = workspaces_root.resolve()
        self.default_scenario = default_scenario
        self.step_delay_seconds = step_delay_seconds
        self._sessions: dict[uuid.UUID, _FakeTrackedSession] = {}
        self._scenario_overrides: dict[uuid.UUID, FakeScenario] = {}

    def set_scenario(self, session_id: uuid.UUID, scenario: FakeScenario) -> None:
        self._scenario_overrides[session_id] = scenario

    def identify(self) -> RuntimeIdentity:
        return RuntimeIdentity(
            runtime_name="FakeAgentRuntime (Simulated Test Double)",
            adapter_kind="fake_runtime",
            binary_path=None,
            is_simulated=True,
            version="fake-1.0",
            sandbox_required=True,
            tool_permission_required="strict",
        )

    async def start_session(self, request: RuntimeInstructionRequest) -> RuntimeSessionHandle:
        validate_workspace_path(request.workspace_path, self.workspaces_root)
        scenario = self._scenario_overrides.get(request.session_id, self.default_scenario)
        loop = asyncio.get_running_loop()
        handle = RuntimeSessionHandle(
            session_id=request.session_id,
            identity=self.identify(),
            status="pending",
            workspace_path=str(request.workspace_path.resolve()),
        )
        tracked = _FakeTrackedSession(
            request=request,
            handle=handle,
            scenario=scenario,
            parser=AntigravityNdjsonParser(session_id=request.session_id, is_simulated=True),
            result_future=loop.create_future(),
        )
        self._sessions[request.session_id] = tracked
        return handle

    async def get_status(self, session_id: uuid.UUID) -> RuntimeSessionStatus:
        tracked = self._sessions.get(session_id)
        if tracked is None:
            raise KeyError(f"Unknown fake runtime session: {session_id}")
        return tracked.status

    async def interrupt_session(
        self,
        session_id: uuid.UUID,
        *,
        reason: str = "interrupted_by_ceo",
    ) -> bool:
        tracked = self._sessions.get(session_id)
        if tracked is None:
            return False
        if tracked.status in {"completed", "failed", "interrupted", "timed_out"}:
            return False
        tracked.interrupted = True
        tracked.interrupt_reason = reason
        tracked.status = "interrupted"
        return True

    async def get_result(self, session_id: uuid.UUID) -> RuntimeExecutionResult:
        tracked = self._sessions.get(session_id)
        if tracked is None:
            raise KeyError(f"Unknown fake runtime session: {session_id}")
        if tracked.result_future is None:
            raise RuntimeError("Fake session missing result future.")
        return await tracked.result_future

    def build_ndjson_lines(
        self, request: RuntimeInstructionRequest, scenario: FakeScenario
    ) -> list[str]:
        """Generate representative stream-json NDJSON lines without any real LLM call."""
        conv_id = f"fake-conv-{request.session_id}"
        if scenario == "always_proceed_violation":
            return [
                json.dumps(
                    {
                        "event": "init",
                        "conversation_id": conv_id,
                        "init": {"permission_mode": "always-proceed"},
                    }
                )
            ]

        init_line = json.dumps(
            {
                "event": "init",
                "conversation_id": conv_id,
                "init": {"permission_mode": "strict", "simulated": True},
            }
        )
        user_step = json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "conversation_id": conv_id,
                    "step_index": 0,
                    "state": "DONE",
                    "step_type": "user_input",
                },
            }
        )

        if scenario == "malformed_ndjson":
            return [
                init_line,
                "{malformed-json-line",
                json.dumps(
                    {
                        "event": "result",
                        "result": {
                            "conversation_id": conv_id,
                            "status": "ERROR",
                            "error_code": "MALFORMED_STREAM",
                            "error": "Simulated malformed NDJSON recovery test.",
                        },
                    }
                ),
            ]

        if scenario == "tool_and_permission":
            return [
                init_line,
                user_step,
                json.dumps(
                    {
                        "event": "step_update",
                        "step_update": {
                            "conversation_id": conv_id,
                            "step_type": "tool_use",
                            "data": {
                                "tool_call_id": "fake_call_1",
                                "name": "run_command",
                                "arguments": {"command": "git status"},
                            },
                        },
                    }
                ),
                json.dumps(
                    {
                        "event": "step_update",
                        "step_update": {
                            "conversation_id": conv_id,
                            "step_type": "permission_request",
                            "data": {
                                "request_id": "fake_perm_1",
                                "permission_resource": "command(git status)",
                            },
                        },
                    }
                ),
            ]

        if scenario == "error":
            return [
                init_line,
                user_step,
                json.dumps(
                    {
                        "event": "result",
                        "result": {
                            "conversation_id": conv_id,
                            "status": "ERROR",
                            "error_code": "SIMULATED_RUNTIME_ERROR",
                            "error": "Simulated runtime execution failure.",
                        },
                    }
                ),
            ]

        return [
            init_line,
            user_step,
            json.dumps(
                {
                    "event": "step_update",
                    "step_update": {
                        "conversation_id": conv_id,
                        "step_index": 1,
                        "state": "ACTIVE",
                        "step_type": "agent_response",
                        "text_delta": "SIMULATED_RUNTIME_OK",
                    },
                }
            ),
            json.dumps(
                {
                    "event": "result",
                    "result": {
                        "conversation_id": conv_id,
                        "status": "SUCCESS",
                        "response": "SIMULATED_RUNTIME_OK\n",
                        "duration_seconds": 0.01,
                        "usage": {
                            "input_tokens": 120,
                            "output_tokens": 12,
                            "thinking_tokens": 0,
                            "cache_read_tokens": 0,
                            "total_tokens": 132,
                        },
                    },
                }
            ),
        ]

    async def stream_events(self, handle: RuntimeSessionHandle) -> AsyncIterator[RuntimeEvent]:
        tracked = self._sessions.get(handle.session_id)
        if tracked is None:
            raise KeyError(f"Unknown fake runtime session: {handle.session_id}")

        tracked.started_monotonic = time.monotonic()
        tracked.status = "running"

        try:
            if tracked.scenario == "sandbox_unavailable":
                tracked.status = "failed"
                tracked.error_code = "SANDBOX_UNAVAILABLE"
                tracked.error_message = (
                    "Simulated Terminal sandbox unavailable; never bypassed."
                )
                evt = RuntimeEvent(
                    event_type="runtime.error",
                    session_id=tracked.request.session_id,
                    is_simulated=True,
                    sequence=1,
                    error_code=tracked.error_code,
                    error_message=tracked.error_message,
                )
                tracked.events.append(evt)
                yield evt
                return

            if tracked.scenario == "timeout":
                tracked.status = "timed_out"
                tracked.error_code = "RUNTIME_TIMEOUT"
                tracked.error_message = (
                    f"Simulated timeout after {tracked.request.timeout_seconds}s."
                )
                evt = RuntimeEvent(
                    event_type="runtime.error",
                    session_id=tracked.request.session_id,
                    is_simulated=True,
                    sequence=1,
                    error_code=tracked.error_code,
                    error_message=tracked.error_message,
                )
                tracked.events.append(evt)
                yield evt
                return

            lines = self.build_ndjson_lines(tracked.request, tracked.scenario)
            for idx, line in enumerate(lines):
                if self.step_delay_seconds > 0:
                    await asyncio.sleep(self.step_delay_seconds)
                if tracked.interrupted or (tracked.scenario == "interrupted" and idx >= 2):
                    tracked.status = "interrupted"
                    tracked.error_code = "INTERRUPTED"
                    tracked.error_message = (
                        tracked.interrupt_reason or "Simulated session interruption."
                    )
                    int_evt = RuntimeEvent(
                        event_type="runtime.session_interrupted",
                        session_id=tracked.request.session_id,
                        external_session_id=tracked.parser.external_session_id,
                        is_simulated=True,
                        sequence=len(tracked.events) + 1,
                        error_code=tracked.error_code,
                        error_message=tracked.error_message,
                    )
                    tracked.events.append(int_evt)
                    yield int_evt
                    return

                for evt in tracked.parser.parse_line(line):
                    if evt.observed_permission_mode is not None:
                        tracked.observed_permission_mode = evt.observed_permission_mode
                    if evt.event_type == "runtime.progress" and evt.text_delta:
                        tracked.response_chunks.append(evt.text_delta)
                    elif evt.event_type == "runtime.tool_requested":
                        tracked.tool_requests.append(
                            {"tool_name": evt.tool_name, "tool_call_id": evt.tool_call_id}
                        )
                    elif evt.event_type == "runtime.permission_required":
                        tracked.status = "waiting_permission"
                        tracked.permission_requests.append(
                            {
                                "request_id": evt.permission_request_id,
                                "permission_resource": evt.permission_resource,
                            }
                        )
                    elif evt.event_type == "runtime.error":
                        tracked.status = "failed"
                        tracked.error_code = evt.error_code
                        tracked.error_message = evt.error_message
                    elif evt.event_type == "runtime.session_completed":
                        tracked.status = "completed"
                        if evt.text_delta and not tracked.response_chunks:
                            tracked.response_chunks.append(evt.text_delta)
                    if evt.usage is not None:
                        tracked.usage = evt.usage
                    tracked.events.append(evt)
                    yield evt
                    if evt.error_code == "PERMISSION_MODE_VIOLATION":
                        return
        finally:
            if tracked.result_future is not None and not tracked.result_future.done():
                duration_ms = max(0, int((time.monotonic() - tracked.started_monotonic) * 1000))
                tracked.result_future.set_result(
                    RuntimeExecutionResult(
                        session_id=tracked.request.session_id,
                        external_session_id=tracked.parser.external_session_id,
                        identity=self.identify(),
                        status=tracked.status,
                        response_text="".join(tracked.response_chunks).strip(),
                        observed_permission_mode=tracked.observed_permission_mode,
                        sandbox_enforced=tracked.error_code != "SANDBOX_UNAVAILABLE",
                        duration_ms=duration_ms,
                        usage=tracked.usage,
                        tool_requests=tracked.tool_requests,
                        permission_requests=tracked.permission_requests,
                        deliverable_paths=[],
                        error_code=tracked.error_code,
                        error_message=tracked.error_message,
                        is_simulated=True,
                        events=list(tracked.events),
                    )
                )
