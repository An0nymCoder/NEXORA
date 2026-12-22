"""Declarative cgroups v2, seccomp, and container sandbox profile for NEXORA Runtime."""

from __future__ import annotations

import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.modules.runtime.lifecycle import ResourceLimits

DEFAULT_SECCOMP_PROFILE_REL = "infrastructure/docker/seccomp-nexora-runtime.json"


@dataclass(frozen=True, slots=True)
class SandboxProfile:
    """Target OS-level isolation envelope for future containerized Antigravity execution."""

    cgroups_v2_memory_max_bytes: int
    cgroups_v2_cpu_quota_us: int = 50_000
    cgroups_v2_cpu_period_us: int = 100_000
    cgroups_v2_pids_max: int = 16
    network_mode: str = "none"
    read_only_root: bool = True
    no_new_privileges: bool = True
    drop_all_capabilities: bool = True
    seccomp_profile_path: str = DEFAULT_SECCOMP_PROFILE_REL

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_sandbox_profile(limits: ResourceLimits) -> SandboxProfile:
    """Derive a cgroups v2 + seccomp sandbox profile from session ResourceLimits."""
    return SandboxProfile(
        cgroups_v2_memory_max_bytes=max(64, limits.max_memory_mb) * 1024 * 1024,
        cgroups_v2_pids_max=max(4, limits.max_processes),
    )


def build_docker_sandbox_args(
    *,
    profile: SandboxProfile,
    workspace_work_dir: Path,
    image: str = "nexora-runtime-sandbox:local",
) -> list[str]:
    """Build hardened container run arguments (for review/future use; never executed in Phase 9)."""
    args = [
        "docker",
        "run",
        "--rm",
        "--init",
        f"--network={profile.network_mode}",
        f"--memory={profile.cgroups_v2_memory_max_bytes}",
        f"--memory-swap={profile.cgroups_v2_memory_max_bytes}",
        f"--cpu-period={profile.cgroups_v2_cpu_period_us}",
        f"--cpu-quota={profile.cgroups_v2_cpu_quota_us}",
        f"--pids-limit={profile.cgroups_v2_pids_max}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        f"--security-opt=seccomp={profile.seccomp_profile_path}",
    ]
    if profile.read_only_root:
        args.extend(["--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m"])
    args.extend(["-v", f"{workspace_work_dir.resolve()}:/workspace/work:rw", image])
    return args


def probe_host_sandbox_capabilities() -> dict[str, Any]:
    """Read-only probe of host cgroups v2, docker, systemd-run, and unshare availability."""
    cgroup_v2 = Path("/sys/fs/cgroup/cgroup.controllers").exists()
    return {
        "cgroup_v2_available": cgroup_v2,
        "docker_available": shutil.which("docker") is not None,
        "systemd_run_available": shutil.which("systemd-run") is not None,
        "unshare_available": shutil.which("unshare") is not None,
    }
