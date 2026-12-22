from __future__ import annotations

import logging
import os
import signal
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.modules.runtime.lifecycle import (
    TERMINAL_RUNTIME_STATES,
    ResourceLimits,
    ResourceUsageSnapshot,
    check_resource_limits,
    validate_runtime_transition,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SupervisedProcessRecord:
    """Tracked process metadata for a supervised runtime session."""

    session_id: uuid.UUID
    organization_id: uuid.UUID
    agent_slug: str
    pid: int | None = None
    pgid: int | None = None
    is_simulated: bool = True
    status: str = "CREATED"
    limits: ResourceLimits = field(default_factory=ResourceLimits)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    started_at: datetime | None = None
    last_heartbeat_at: datetime | None = None
    last_activity_at: datetime | None = None
    output_bytes: int = 0
    memory_mb: float = 0.0
    process_count: int = 1
    restart_count: int = 0
    budget_spent_usd: float = 0.0
    exit_code: int | None = None
    termination_reason: str | None = None
    logs: deque[str] = field(default_factory=lambda: deque(maxlen=500))

    def usage_snapshot(self, now: datetime | None = None) -> ResourceUsageSnapshot:
        ts = now or datetime.now(UTC)
        elapsed = (ts - self.started_at).total_seconds() if self.started_at else 0.0
        idle_ref = self.last_activity_at or self.started_at or ts
        idle = max(0.0, (ts - idle_ref).total_seconds())
        return ResourceUsageSnapshot(
            elapsed_seconds=max(0.0, elapsed),
            idle_seconds=idle,
            memory_mb=self.memory_mb,
            process_count=self.process_count,
            output_bytes=self.output_bytes,
            retries_used=self.restart_count,
            budget_spent_usd=self.budget_spent_usd,
        )


def _is_os_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class ProcessSupervisor:
    """In-memory process & lifecycle supervisor for NEXORA runtime sessions."""

    def __init__(self) -> None:
        self._records: dict[uuid.UUID, SupervisedProcessRecord] = {}

    def register(
        self,
        *,
        session_id: uuid.UUID,
        organization_id: uuid.UUID,
        agent_slug: str,
        limits: ResourceLimits | None = None,
        is_simulated: bool = True,
    ) -> SupervisedProcessRecord:
        record = SupervisedProcessRecord(
            session_id=session_id,
            organization_id=organization_id,
            agent_slug=agent_slug,
            limits=limits or ResourceLimits(),
            is_simulated=is_simulated,
        )
        self._records[session_id] = record
        return record

    def get(self, session_id: uuid.UUID) -> SupervisedProcessRecord | None:
        return self._records.get(session_id)

    def transition(
        self,
        session_id: uuid.UUID,
        target_state: str,
        *,
        reason: str | None = None,
    ) -> SupervisedProcessRecord:
        record = self._require(session_id)
        new_state = validate_runtime_transition(record.status, target_state)
        record.status = new_state
        now = datetime.now(UTC)
        if new_state == "RUNNING" and record.started_at is None:
            record.started_at = now
            record.last_heartbeat_at = now
            record.last_activity_at = now
        if reason:
            record.termination_reason = reason
            record.logs.append(f"[{now.isoformat()}] {new_state}: {reason}")
        else:
            record.logs.append(f"[{now.isoformat()}] -> {new_state}")
        return record

    def attach_pid(
        self,
        session_id: uuid.UUID,
        *,
        pid: int,
        pgid: int | None = None,
    ) -> SupervisedProcessRecord:
        record = self._require(session_id)
        record.pid = pid
        record.pgid = pgid if pgid is not None else pid
        return record

    def record_heartbeat(
        self,
        session_id: uuid.UUID,
        *,
        now: datetime | None = None,
        memory_mb: float | None = None,
        process_count: int | None = None,
    ) -> SupervisedProcessRecord:
        record = self._require(session_id)
        ts = now or datetime.now(UTC)
        record.last_heartbeat_at = ts
        record.last_activity_at = ts
        if memory_mb is not None:
            record.memory_mb = max(0.0, memory_mb)
        if process_count is not None:
            record.process_count = max(0, process_count)
        return record

    def record_output(self, session_id: uuid.UUID, byte_count: int) -> list[str]:
        record = self._require(session_id)
        record.output_bytes += max(0, byte_count)
        record.last_activity_at = datetime.now(UTC)
        return check_resource_limits(record.limits, record.usage_snapshot())

    def check_health(
        self,
        session_id: uuid.UUID,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        record = self._require(session_id)
        ts = now or datetime.now(UTC)
        usage = record.usage_snapshot(ts)
        violations = check_resource_limits(record.limits, usage)
        crashed = False
        if (
            not record.is_simulated
            and record.status == "RUNNING"
            and record.pid is not None
            and not _is_os_pid_alive(record.pid)
        ):
            crashed = True
            violations.append("process_crashed")

        if violations and record.status in {"RUNNING", "PAUSED", "STARTING"}:
            target = (
                "TIMED_OUT"
                if ("max_duration_exceeded" in violations or "max_idle_exceeded" in violations)
                else "FAILED"
            )
            self._terminate_os_group(record, force=False)
            validate_runtime_transition(record.status, target)
            record.status = target
            record.termination_reason = ",".join(violations)
            record.logs.append(f"[{ts.isoformat()}] {target}: {record.termination_reason}")

        return {
            "session_id": str(session_id),
            "status": record.status,
            "crashed": crashed,
            "violations": violations,
            "usage": usage.to_dict(),
        }

    def _terminate_os_group(self, record: SupervisedProcessRecord, *, force: bool = False) -> None:
        if record.is_simulated:
            return
        sig = signal.SIGKILL if force else signal.SIGTERM
        if record.pgid is not None and record.pgid > 0:
            try:
                os.killpg(record.pgid, sig)
            except (ProcessLookupError, PermissionError, OSError) as exc:
                logger.warning(
                    "Signal %s to pgid %s failed for session %s: %s",
                    sig.name,
                    record.pgid,
                    record.session_id,
                    exc,
                )
        elif record.pid is not None and record.pid > 0:
            try:
                os.kill(record.pid, sig)
            except (ProcessLookupError, PermissionError, OSError) as exc:
                logger.warning(
                    "Signal %s to pid %s failed for session %s: %s",
                    sig.name,
                    record.pid,
                    record.session_id,
                    exc,
                )
        self._reap_zombie(record)

    @staticmethod
    def _reap_zombie(record: SupervisedProcessRecord) -> None:
        if record.is_simulated or record.pid is None or record.pid <= 0:
            return
        try:
            waited_pid, wait_status = os.waitpid(record.pid, os.WNOHANG)
            if waited_pid == record.pid and hasattr(os, "waitstatus_to_exitcode"):
                record.exit_code = os.waitstatus_to_exitcode(wait_status)
        except (ChildProcessError, OSError):
            pass

    def pause(
        self, session_id: uuid.UUID, *, reason: str = "paused_by_ceo"
    ) -> SupervisedProcessRecord:
        record = self._require(session_id)
        if not record.is_simulated and record.pgid is not None and hasattr(signal, "SIGSTOP"):
            try:
                os.killpg(record.pgid, signal.SIGSTOP)
            except (ProcessLookupError, PermissionError, OSError) as exc:
                logger.warning("SIGSTOP failed for session %s: %s", session_id, exc)
        return self.transition(session_id, "PAUSED", reason=reason)

    def resume(
        self, session_id: uuid.UUID, *, reason: str = "resumed_by_ceo"
    ) -> SupervisedProcessRecord:
        record = self._require(session_id)
        if not record.is_simulated and record.pgid is not None and hasattr(signal, "SIGCONT"):
            try:
                os.killpg(record.pgid, signal.SIGCONT)
            except (ProcessLookupError, PermissionError, OSError) as exc:
                logger.warning("SIGCONT failed for session %s: %s", session_id, exc)
        rec = self.transition(session_id, "RUNNING", reason=reason)
        rec.last_activity_at = datetime.now(UTC)
        rec.last_heartbeat_at = datetime.now(UTC)
        return rec

    def stop(
        self,
        session_id: uuid.UUID,
        *,
        force: bool = False,
        reason: str = "terminated",
        target_state: str = "TERMINATED",
    ) -> SupervisedProcessRecord:
        record = self._require(session_id)
        self._terminate_os_group(record, force=force)
        if record.status not in TERMINAL_RUNTIME_STATES:
            return self.transition(session_id, target_state, reason=reason)
        return record

    def reap_orphans(
        self,
        *,
        active_pids: set[int] | None = None,
        force: bool = False,
    ) -> list[uuid.UUID]:
        """Terminate and reap OS processes belonging to terminal sessions."""
        reaped: list[uuid.UUID] = []
        for sid in self.detect_orphans(active_pids=active_pids):
            record = self._records.get(sid)
            if record is None:
                continue
            self._terminate_os_group(record, force=force)
            record.logs.append(f"[{datetime.now(UTC).isoformat()}] orphan_reaped")
            reaped.append(sid)
        return reaped

    def detect_orphans(self, *, active_pids: set[int] | None = None) -> list[uuid.UUID]:
        """Return session_ids whose OS process is alive while session is terminal (or missing)."""
        orphans: list[uuid.UUID] = []
        for sid, rec in self._records.items():
            if rec.pid is None or rec.is_simulated:
                continue
            alive = (
                (rec.pid in active_pids)
                if active_pids is not None
                else _is_os_pid_alive(rec.pid)
            )
            if alive and rec.status in TERMINAL_RUNTIME_STATES:
                orphans.append(sid)
        return orphans

    def can_restart(self, session_id: uuid.UUID) -> bool:
        record = self._require(session_id)
        if record.status in {"CANCELLED", "TERMINATED", "COMPLETED"}:
            return False
        return record.restart_count < record.limits.max_retries

    def remove(self, session_id: uuid.UUID) -> None:
        self._records.pop(session_id, None)

    def _require(self, session_id: uuid.UUID) -> SupervisedProcessRecord:
        rec = self._records.get(session_id)
        if rec is None:
            raise KeyError(f"Unknown supervised session: {session_id}")
        return rec
