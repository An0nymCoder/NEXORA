from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

RUNTIME_STATES: tuple[str, ...] = (
    "CREATED",
    "VALIDATING",
    "READY",
    "STARTING",
    "RUNNING",
    "PAUSED",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "TIMED_OUT",
    "TERMINATED",
)

TERMINAL_RUNTIME_STATES: frozenset[str] = frozenset(
    {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT", "TERMINATED"}
)

ALLOWED_RUNTIME_TRANSITIONS: dict[str, frozenset[str]] = {
    "CREATED": frozenset({"VALIDATING", "CANCELLED", "FAILED", "TERMINATED"}),
    "VALIDATING": frozenset({"READY", "FAILED", "CANCELLED", "TERMINATED"}),
    "READY": frozenset({"STARTING", "CANCELLED", "FAILED", "TERMINATED"}),
    "STARTING": frozenset({"RUNNING", "FAILED", "CANCELLED", "TIMED_OUT", "TERMINATED"}),
    "RUNNING": frozenset(
        {"PAUSED", "COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT", "TERMINATED"}
    ),
    "PAUSED": frozenset({"RUNNING", "CANCELLED", "TIMED_OUT", "TERMINATED", "FAILED"}),
    "COMPLETED": frozenset(),
    "FAILED": frozenset(),
    "CANCELLED": frozenset(),
    "TIMED_OUT": frozenset(),
    "TERMINATED": frozenset(),
}


class RuntimeLifecycleError(ValueError):
    """Raised when an invalid runtime session state transition is attempted."""


def validate_runtime_transition(current_state: str, target_state: str) -> str:
    """Validate and return target_state if transition is allowed; otherwise raise."""
    cur = current_state.upper()
    tgt = target_state.upper()
    if cur not in ALLOWED_RUNTIME_TRANSITIONS:
        raise RuntimeLifecycleError(f"Unknown runtime state: {current_state}")
    if tgt not in ALLOWED_RUNTIME_TRANSITIONS:
        raise RuntimeLifecycleError(f"Unknown target runtime state: {target_state}")
    if tgt not in ALLOWED_RUNTIME_TRANSITIONS[cur]:
        raise RuntimeLifecycleError(
            f"Forbidden runtime state transition: {cur} -> {tgt}"
        )
    return tgt


@dataclass(frozen=True, slots=True)
class ResourceLimits:
    """Configurable per-session resource limits."""

    max_duration_seconds: int = 60
    max_memory_mb: int = 512
    max_processes: int = 8
    max_output_bytes: int = 524_288
    max_retries: int = 2
    max_budget_usd: float = 0.0
    max_idle_seconds: int = 30

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ResourceUsageSnapshot:
    """Observed resource usage for a runtime session."""

    elapsed_seconds: float = 0.0
    idle_seconds: float = 0.0
    memory_mb: float = 0.0
    process_count: int = 0
    output_bytes: int = 0
    retries_used: int = 0
    budget_spent_usd: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_resource_limits(
    limits: ResourceLimits,
    usage: ResourceUsageSnapshot,
) -> list[str]:
    """Return a list of violated resource limit codes (empty if within limits)."""
    violations: list[str] = []
    if usage.elapsed_seconds > limits.max_duration_seconds:
        violations.append("max_duration_exceeded")
    if usage.idle_seconds > limits.max_idle_seconds:
        violations.append("max_idle_exceeded")
    if usage.memory_mb > limits.max_memory_mb:
        violations.append("max_memory_exceeded")
    if usage.process_count > limits.max_processes:
        violations.append("max_processes_exceeded")
    if usage.output_bytes > limits.max_output_bytes:
        violations.append("max_output_bytes_exceeded")
    if usage.retries_used > limits.max_retries:
        violations.append("max_retries_exceeded")
    if limits.max_budget_usd > 0.0 and usage.budget_spent_usd > limits.max_budget_usd:
        violations.append("max_budget_exceeded")
    return violations


def apply_posix_resource_limits(
    limits: ResourceLimits,
    *,
    strict: bool = False,
) -> list[str]:
    """Apply POSIX RLIMIT enforcement for child processes on Linux.

    When strict=True, raises RuntimeLifecycleError if any required limit cannot be applied.
    Returns a list of non-fatal warning messages when strict=False.
    """
    warnings: list[str] = []
    try:
        import resource
    except ImportError as exc:
        msg = f"resource module unavailable: {exc}"
        if strict:
            raise RuntimeLifecycleError(msg) from exc
        return [msg]

    def _apply_one(name: str, res_id: int, soft: int, hard: int) -> None:
        try:
            cur_soft, cur_hard = resource.getrlimit(res_id)
            target_hard = min(hard, cur_hard) if cur_hard > 0 else hard
            target_soft = min(soft, target_hard)
            if cur_soft == target_soft and cur_hard == target_hard:
                return
            resource.setrlimit(res_id, (target_soft, target_hard))
        except (ValueError, OSError) as exc:
            msg = f"Failed to apply {name}: {exc}"
            if strict:
                raise RuntimeLifecycleError(msg) from exc
            warnings.append(msg)

    mem_bytes = max(1, limits.max_memory_mb) * 1024 * 1024
    _apply_one("RLIMIT_AS", resource.RLIMIT_AS, mem_bytes, mem_bytes)

    cpu_limit = max(1, limits.max_duration_seconds)
    _apply_one("RLIMIT_CPU", resource.RLIMIT_CPU, cpu_limit, cpu_limit)

    nofile_limit = 256
    _apply_one("RLIMIT_NOFILE", resource.RLIMIT_NOFILE, nofile_limit, nofile_limit)

    if hasattr(resource, "RLIMIT_NPROC"):
        nproc_limit = max(1, limits.max_processes)
        _apply_one("RLIMIT_NPROC", resource.RLIMIT_NPROC, nproc_limit, nproc_limit)

    if hasattr(resource, "RLIMIT_FSIZE"):
        fsize_limit = max(64 * 1024, limits.max_output_bytes * 4)
        _apply_one("RLIMIT_FSIZE", resource.RLIMIT_FSIZE, fsize_limit, fsize_limit)

    if hasattr(resource, "RLIMIT_CORE"):
        _apply_one("RLIMIT_CORE", resource.RLIMIT_CORE, 0, 0)

    return warnings
