from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.modules.runtime.ndjson_parser import AntigravityNdjsonParser
from app.modules.runtime.port import AgentRuntimePort
from app.modules.runtime.security import (
    AUTHORIZED_ANTIGRAVITY_BINARY,
    RuntimeSecurityError,
    build_antigravity_cli_args,
    build_sanitized_subprocess_env,
    validate_binary_path,
)
from app.schemas.runtime import (
    RuntimeEvent,
    RuntimeExecutionResult,
    RuntimeIdentity,
    RuntimeInstructionRequest,
    RuntimeSessionHandle,
    RuntimeSessionStatus,
    RuntimeUsageStats,
)

logger = logging.getLogger(__name__)

SubprocessFactory = Callable[..., Awaitable[Any]]


@dataclass
class _TrackedAntigravitySession:
    request: RuntimeInstructionRequest
    handle: RuntimeSessionHandle
    argv: list[str]
    work_dir: Path
    parser: AntigravityNdjsonParser
    status: RuntimeSessionStatus = "pending"
    process: Any | None = None
    interrupted: bool = False
    interrupt_reason: str | None = None
    events: list[RuntimeEvent] = field(default_factory=list)
    response_chunks: list[str] = field(default_factory=list)
    tool_requests: list[dict[str, Any]] = field(default_factory=list)
    permission_requests: list[dict[str, Any]] = field(default_factory=list)
    observed_permission_mode: str | None = None
    structured_output: dict[str, Any] | None = None
    usage: RuntimeUsageStats = field(default_factory=RuntimeUsageStats)
    error_code: str | None = None
    error_message: str | None = None
    result_future: asyncio.Future[RuntimeExecutionResult] | None = None
    streamed: bool = False
    started_monotonic: float = field(default_factory=time.monotonic)


class AntigravityRuntimeAdapter(AgentRuntimePort):
    """Subprocess adapter executing only the protected /usr/local/libexec/agy/agy binary."""

    def __init__(
        self,
        *,
        workspaces_root: Path,
        binary_path: str | Path = AUTHORIZED_ANTIGRAVITY_BINARY,
        max_concurrent_sessions: int = 2,
        subprocess_exec: SubprocessFactory = asyncio.create_subprocess_exec,
        require_existing_binary: bool = True,
    ) -> None:
        self.binary_path = validate_binary_path(binary_path)
        self.workspaces_root = workspaces_root.resolve()
        self.max_concurrent_sessions = max(1, max_concurrent_sessions)
        self._semaphore = asyncio.Semaphore(self.max_concurrent_sessions)
        self._subprocess_exec = subprocess_exec
        self._require_existing_binary = require_existing_binary
        self._sessions: dict[uuid.UUID, _TrackedAntigravitySession] = {}

    def identify(self) -> RuntimeIdentity:
        return RuntimeIdentity(
            runtime_name="Google Antigravity CLI",
            adapter_kind="antigravity_cli",
            binary_path=str(self.binary_path),
            is_simulated=False,
            version="1.6.0",
            sandbox_required=True,
            tool_permission_required="strict",
        )

    def _verify_binary_ready(self) -> None:
        if not self._require_existing_binary:
            return
        if not self.binary_path.exists():
            raise RuntimeSecurityError(
                f"Protected Antigravity binary not found at '{self.binary_path}'."
            )
        if self.binary_path.is_symlink() or not self.binary_path.is_file():
            raise RuntimeSecurityError(
                f"Antigravity binary '{self.binary_path}' must be a regular file, not a symlink."
            )
        if not os.access(self.binary_path, os.X_OK):
            raise RuntimeSecurityError(
                f"Antigravity binary '{self.binary_path}' is not executable."
            )

    def _prune_terminal_sessions(self, max_kept: int = 100) -> None:
        if len(self._sessions) <= max_kept:
            return
        terminal = {"completed", "failed", "interrupted", "timed_out"}
        to_remove = [
            sid
            for sid, tracked in self._sessions.items()
            if tracked.status in terminal
        ]
        excess = len(self._sessions) - max_kept
        for sid in to_remove[:excess]:
            self._sessions.pop(sid, None)

    async def start_session(self, request: RuntimeInstructionRequest) -> RuntimeSessionHandle:
        if request.session_id in self._sessions:
            raise ValueError(f"Runtime session '{request.session_id}' already exists.")
        self._prune_terminal_sessions()

        self._verify_binary_ready()
        argv = build_antigravity_cli_args(
            binary_path=self.binary_path,
            request=request,
            workspaces_root=self.workspaces_root,
        )
        work_dir = (request.workspace_path / "work").resolve()
        work_dir.mkdir(parents=True, exist_ok=True)

        loop = asyncio.get_running_loop()
        handle = RuntimeSessionHandle(
            session_id=request.session_id,
            identity=self.identify(),
            status="pending",
            workspace_path=str(request.workspace_path.resolve()),
        )
        tracked = _TrackedAntigravitySession(
            request=request,
            handle=handle,
            argv=argv,
            work_dir=work_dir,
            parser=AntigravityNdjsonParser(session_id=request.session_id, is_simulated=False),
            result_future=loop.create_future(),
        )
        self._sessions[request.session_id] = tracked
        return handle

    async def get_status(self, session_id: uuid.UUID) -> RuntimeSessionStatus:
        tracked = self._sessions.get(session_id)
        if tracked is None:
            raise KeyError(f"Unknown runtime session: {session_id}")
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
        await self._terminate_process(tracked.process)
        return True

    async def get_result(self, session_id: uuid.UUID) -> RuntimeExecutionResult:
        tracked = self._sessions.get(session_id)
        if tracked is None:
            raise KeyError(f"Unknown runtime session: {session_id}")
        if tracked.result_future is None:
            raise RuntimeError("Runtime session missing result future.")
        return await tracked.result_future

    async def stream_events(self, handle: RuntimeSessionHandle) -> AsyncIterator[RuntimeEvent]:
        tracked = self._sessions.get(handle.session_id)
        if tracked is None:
            raise KeyError(f"Unknown runtime session: {handle.session_id}")
        if tracked.streamed:
            raise RuntimeError(f"Session '{handle.session_id}' stream already consumed.")
        tracked.streamed = True

        async with self._semaphore:
            tracked.started_monotonic = time.monotonic()
            if tracked.interrupted:
                event = RuntimeEvent(
                    event_type="runtime.session_interrupted",
                    session_id=tracked.request.session_id,
                    is_simulated=False,
                    sequence=1,
                    error_code="INTERRUPTED_BEFORE_START",
                    error_message=tracked.interrupt_reason or "Session interrupted.",
                )
                tracked.events.append(event)
                self._finalize_session(tracked)
                yield event
                return

            env = build_sanitized_subprocess_env()
            try:
                proc = await self._subprocess_exec(
                    *tracked.argv,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=str(tracked.work_dir),
                    env=env,
                    start_new_session=True,
                )
            except Exception as exc:
                tracked.status = "failed"
                tracked.error_code = "PROCESS_SPAWN_FAILED"
                tracked.error_message = f"Failed to spawn Antigravity process: {exc}"
                err_event = RuntimeEvent(
                    event_type="runtime.error",
                    session_id=tracked.request.session_id,
                    is_simulated=False,
                    sequence=1,
                    error_code=tracked.error_code,
                    error_message=tracked.error_message,
                )
                tracked.events.append(err_event)
                self._finalize_session(tracked)
                yield err_event
                return

            tracked.process = proc
            tracked.status = "running"
            stderr_lines: list[str] = []
            stderr_task = asyncio.create_task(
                self._drain_stderr(proc.stderr, stderr_lines, tracked.request.max_output_bytes)
            )
            total_bytes = 0
            deadline = tracked.started_monotonic + float(tracked.request.timeout_seconds)

            try:
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        await self._terminate_process(proc)
                        tracked.status = "timed_out"
                        tracked.error_code = "RUNTIME_TIMEOUT"
                        tracked.error_message = (
                            f"Runtime exceeded {tracked.request.timeout_seconds}s timeout."
                        )
                        timeout_evt = RuntimeEvent(
                            event_type="runtime.error",
                            session_id=tracked.request.session_id,
                            external_session_id=tracked.parser.external_session_id,
                            is_simulated=False,
                            sequence=len(tracked.events) + 1,
                            error_code=tracked.error_code,
                            error_message=tracked.error_message,
                        )
                        tracked.events.append(timeout_evt)
                        yield timeout_evt
                        break

                    if tracked.interrupted:
                        await self._terminate_process(proc)
                        tracked.status = "interrupted"
                        int_evt = RuntimeEvent(
                            event_type="runtime.session_interrupted",
                            session_id=tracked.request.session_id,
                            external_session_id=tracked.parser.external_session_id,
                            is_simulated=False,
                            sequence=len(tracked.events) + 1,
                            error_code="INTERRUPTED",
                            error_message=tracked.interrupt_reason or "Interrupted by governance.",
                        )
                        tracked.events.append(int_evt)
                        yield int_evt
                        break

                    try:
                        raw_bytes = await asyncio.wait_for(
                            proc.stdout.readline(),
                            timeout=remaining,
                        )
                    except TimeoutError:
                        await self._terminate_process(proc)
                        tracked.status = "timed_out"
                        tracked.error_code = "RUNTIME_TIMEOUT"
                        tracked.error_message = (
                            f"Runtime exceeded {tracked.request.timeout_seconds}s timeout."
                        )
                        timeout_evt = RuntimeEvent(
                            event_type="runtime.error",
                            session_id=tracked.request.session_id,
                            external_session_id=tracked.parser.external_session_id,
                            is_simulated=False,
                            sequence=len(tracked.events) + 1,
                            error_code=tracked.error_code,
                            error_message=tracked.error_message,
                        )
                        tracked.events.append(timeout_evt)
                        yield timeout_evt
                        break

                    if not raw_bytes:
                        break

                    total_bytes += len(raw_bytes)
                    if total_bytes > tracked.request.max_output_bytes:
                        await self._terminate_process(proc)
                        tracked.status = "failed"
                        tracked.error_code = "OUTPUT_LIMIT_EXCEEDED"
                        tracked.error_message = (
                            f"Runtime output exceeded {tracked.request.max_output_bytes} bytes."
                        )
                        limit_evt = RuntimeEvent(
                            event_type="runtime.error",
                            session_id=tracked.request.session_id,
                            external_session_id=tracked.parser.external_session_id,
                            is_simulated=False,
                            sequence=len(tracked.events) + 1,
                            error_code=tracked.error_code,
                            error_message=tracked.error_message,
                        )
                        tracked.events.append(limit_evt)
                        yield limit_evt
                        break

                    line = raw_bytes.decode("utf-8", errors="replace")
                    parsed_events = tracked.parser.parse_line(line)
                    for evt in parsed_events:
                        self._apply_event_state(tracked, evt, line)
                        tracked.events.append(evt)
                        yield evt
                        if evt.error_code == "PERMISSION_MODE_VIOLATION":
                            await self._terminate_process(proc)
                            break

                    if tracked.error_code == "PERMISSION_MODE_VIOLATION":
                        break

                await stderr_task
                stderr_joined = "\n".join(stderr_lines)
                if "Terminal sandbox unavailable" in stderr_joined:
                    tracked.status = "failed"
                    tracked.error_code = "SANDBOX_UNAVAILABLE"
                    tracked.error_message = (
                        "Antigravity reported Terminal sandbox unavailable; execution rejected."
                    )
                    sb_evt = RuntimeEvent(
                        event_type="runtime.error",
                        session_id=tracked.request.session_id,
                        external_session_id=tracked.parser.external_session_id,
                        is_simulated=False,
                        sequence=len(tracked.events) + 1,
                        error_code=tracked.error_code,
                        error_message=tracked.error_message,
                    )
                    tracked.events.append(sb_evt)
                    yield sb_evt

                return_code = await proc.wait()
                if tracked.status == "running":
                    if return_code == 0:
                        tracked.status = "completed"
                    elif tracked.interrupted:
                        tracked.status = "interrupted"
                    else:
                        tracked.status = "failed"
                        tracked.error_code = tracked.error_code or f"EXIT_CODE_{return_code}"
                        tracked.error_message = (
                            tracked.error_message
                            or f"Antigravity exited with code {return_code}."
                        )
                        exit_evt = RuntimeEvent(
                            event_type="runtime.error",
                            session_id=tracked.request.session_id,
                            external_session_id=tracked.parser.external_session_id,
                            is_simulated=False,
                            sequence=len(tracked.events) + 1,
                            error_code=tracked.error_code,
                            error_message=tracked.error_message,
                        )
                        tracked.events.append(exit_evt)
                        yield exit_evt
            finally:
                if not stderr_task.done():
                    stderr_task.cancel()
                    try:
                        await stderr_task
                    except asyncio.CancelledError:
                        pass
                if getattr(proc, "returncode", None) is None:
                    await self._terminate_process(proc)
                    if tracked.status == "running":
                        tracked.status = "interrupted"
                self._finalize_session(tracked)

    def _apply_event_state(
        self,
        tracked: _TrackedAntigravitySession,
        evt: RuntimeEvent,
        raw_line: str,
    ) -> None:
        if evt.observed_permission_mode is not None:
            tracked.observed_permission_mode = evt.observed_permission_mode
        if evt.event_type == "runtime.progress" and evt.text_delta:
            tracked.response_chunks.append(evt.text_delta)
        elif evt.event_type == "runtime.tool_requested":
            tracked.tool_requests.append(
                {
                    "tool_name": evt.tool_name,
                    "tool_call_id": evt.tool_call_id,
                }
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
        elif evt.event_type == "runtime.session_interrupted":
            tracked.status = "interrupted"
            tracked.error_code = evt.error_code
            tracked.error_message = evt.error_message
        elif evt.event_type == "runtime.session_completed":
            tracked.status = "completed"
            if evt.text_delta and not tracked.response_chunks:
                tracked.response_chunks.append(evt.text_delta)
            try:
                raw_obj = json.loads(raw_line)
                res = raw_obj.get("result")
                if isinstance(res, dict) and isinstance(res.get("structured_output"), dict):
                    tracked.structured_output = res["structured_output"]
            except json.JSONDecodeError:
                pass
        if evt.usage is not None:
            tracked.usage = evt.usage

    def _finalize_session(self, tracked: _TrackedAntigravitySession) -> None:
        if tracked.result_future is None or tracked.result_future.done():
            return
        duration_ms = max(0, int((time.monotonic() - tracked.started_monotonic) * 1000))
        result = RuntimeExecutionResult(
            session_id=tracked.request.session_id,
            external_session_id=tracked.parser.external_session_id,
            identity=self.identify(),
            status=tracked.status,
            response_text="".join(tracked.response_chunks).strip(),
            structured_output=tracked.structured_output,
            observed_permission_mode=tracked.observed_permission_mode,
            sandbox_enforced=tracked.error_code != "SANDBOX_UNAVAILABLE",
            duration_ms=duration_ms,
            usage=tracked.usage,
            tool_requests=tracked.tool_requests,
            permission_requests=tracked.permission_requests,
            deliverable_paths=[],
            error_code=tracked.error_code,
            error_message=tracked.error_message,
            is_simulated=False,
            events=list(tracked.events),
        )
        tracked.result_future.set_result(result)

    @staticmethod
    async def _drain_stderr(stderr_pipe: Any, lines: list[str], max_bytes: int) -> None:
        if stderr_pipe is None:
            return
        collected = 0
        while True:
            chunk = await stderr_pipe.readline()
            if not chunk:
                break
            collected += len(chunk)
            if collected <= max_bytes:
                lines.append(chunk.decode("utf-8", errors="replace").rstrip("\n"))

    @staticmethod
    async def _terminate_process(proc: Any) -> None:
        if proc is None or getattr(proc, "returncode", None) is not None:
            return
        pid = getattr(proc, "pid", None)
        if isinstance(pid, int) and pid > 0:
            try:
                pgid = os.getpgid(pid)
                os.killpg(pgid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError, OSError):
                try:
                    proc.terminate()
                except ProcessLookupError:
                    return
        else:
            try:
                proc.terminate()
            except ProcessLookupError:
                return

        try:
            await asyncio.wait_for(proc.wait(), timeout=1.5)
        except TimeoutError:
            if isinstance(pid, int) and pid > 0:
                try:
                    pgid = os.getpgid(pid)
                    os.killpg(pgid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError, OSError):
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        return
            else:
                try:
                    proc.kill()
                except ProcessLookupError:
                    return
            await proc.wait()
