"""Declarative cgroups v2, seccomp, and container sandbox profile for NEXORA Runtime."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.modules.runtime.lifecycle import ResourceLimits
from app.modules.runtime.security import RuntimeSecurityError

DEFAULT_SECCOMP_PROFILE_REL = "infrastructure/docker/seccomp-nexora-runtime.json"
DEFAULT_SANDBOX_IMAGE = "nexora-runtime-sandbox:local"
DEFAULT_SANDBOX_USER = "10001:10001"
DEFAULT_CONTAINER_WORKDIR = "/workspace/work"
_REPO_ROOT = Path(__file__).resolve().parents[5]

_SAFE_IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]{0,127}$")
_SAFE_CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_SAFE_NUMERIC_USER_RE = re.compile(r"^(\d+):(\d+)$")
_SAFE_ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_SAFE_TMPFS_RE = re.compile(r"^/[A-Za-z0-9._/-]+:[A-Za-z0-9,=]+$")


@dataclass(frozen=True, slots=True)
class SandboxProfile:
    """Target OS-level isolation envelope for containerized Antigravity execution."""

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


def build_sandbox_profile(
    limits: ResourceLimits,
    *,
    seccomp_profile_path: str | Path | None = None,
    network_mode: str = "none",
) -> SandboxProfile:
    """Derive a cgroups v2 + seccomp sandbox profile from session ResourceLimits."""
    if network_mode != "none":
        raise RuntimeSecurityError(
            f"Mode réseau sandbox non autorisé : '{network_mode}'. Seul 'none' est permis."
        )
    seccomp_str = (
        str(seccomp_profile_path)
        if seccomp_profile_path is not None
        else DEFAULT_SECCOMP_PROFILE_REL
    )
    return SandboxProfile(
        cgroups_v2_memory_max_bytes=max(64, limits.max_memory_mb) * 1024 * 1024,
        cgroups_v2_pids_max=max(4, limits.max_processes),
        network_mode=network_mode,
        seccomp_profile_path=seccomp_str,
    )


def resolve_seccomp_profile_path(raw: str | Path | None = None) -> Path:
    """Resolve the seccomp allowlist JSON relative to repository root when relative."""
    candidate = Path(raw) if raw is not None else Path(DEFAULT_SECCOMP_PROFILE_REL)
    if candidate.is_absolute():
        return candidate.resolve()
    return (_REPO_ROOT / candidate).resolve()


def _validate_docker_user(user: str) -> str:
    match = _SAFE_NUMERIC_USER_RE.fullmatch(user.strip())
    if not match:
        raise RuntimeSecurityError(
            f"Utilisateur conteneur invalide '{user}' (format requis : 'uid:gid' non-root)."
        )
    uid, gid = int(match.group(1)), int(match.group(2))
    if uid <= 0 or gid <= 0:
        raise RuntimeSecurityError("Le conteneur sandbox ne peut pas s'exécuter en root.")
    return f"{uid}:{gid}"


def _validate_bind_mount(host_path: Path, container_dest: str, *, mode: str) -> str:
    if host_path.is_symlink():
        raise RuntimeSecurityError(f"Montage symlink interdit : '{host_path}'.")
    resolved = host_path.resolve()
    resolved_str = str(resolved)
    if ":" in resolved_str or "\x00" in resolved_str or "\n" in resolved_str:
        raise RuntimeSecurityError(f"Chemin hôte invalide pour montage Docker : '{resolved_str}'.")
    if (
        not container_dest.startswith("/")
        or ":" in container_dest
        or ".." in Path(container_dest).parts
        or "\x00" in container_dest
    ):
        raise RuntimeSecurityError(f"Destination conteneur invalide : '{container_dest}'.")
    return f"{resolved_str}:{container_dest}:{mode}"


def build_docker_sandbox_args(
    *,
    profile: SandboxProfile,
    workspace_work_dir: Path,
    image: str = DEFAULT_SANDBOX_IMAGE,
    seccomp_profile_path: Path | None = None,
    readonly_mounts: list[tuple[Path, str]] | None = None,
    extra_rw_mounts: list[tuple[Path, str]] | None = None,
    extra_tmpfs: list[str] | None = None,
    env: dict[str, str] | None = None,
    container_name: str | None = None,
    user: str = DEFAULT_SANDBOX_USER,
    workdir: str = DEFAULT_CONTAINER_WORKDIR,
    command: list[str] | None = None,
) -> list[str]:
    """Build hardened Docker CLI arguments enforcing cgroups v2, seccomp, and non-root."""
    if profile.network_mode != "none":
        raise RuntimeSecurityError(
            f"Mode réseau sandbox interdit : '{profile.network_mode}'. Seul 'none' est permis."
        )
    cleaned_image = image.strip()
    if (
        not cleaned_image
        or cleaned_image.startswith("-")
        or not _SAFE_IMAGE_RE.fullmatch(cleaned_image)
    ):
        raise RuntimeSecurityError(f"Image Docker sandbox invalide : '{image}'.")
    safe_user = _validate_docker_user(user)
    if not workdir.startswith("/") or ".." in Path(workdir).parts:
        raise RuntimeSecurityError(f"Répertoire de travail conteneur invalide : '{workdir}'.")

    if seccomp_profile_path is not None:
        resolved_seccomp = seccomp_profile_path.resolve()
        if not resolved_seccomp.exists() or not resolved_seccomp.is_file():
            raise RuntimeSecurityError(
                f"Profil seccomp introuvable : '{resolved_seccomp}'."
            )
        seccomp_arg = str(resolved_seccomp)
    else:
        seccomp_arg = profile.seccomp_profile_path

    args = [
        "docker",
        "run",
        "--rm",
        "--init",
    ]
    if container_name is not None:
        cleaned_name = container_name.strip()
        if not _SAFE_CONTAINER_NAME_RE.fullmatch(cleaned_name):
            raise RuntimeSecurityError(f"Nom de conteneur invalide : '{container_name}'.")
        args.extend(["--name", cleaned_name])

    args.extend(
        [
            f"--user={safe_user}",
            f"--workdir={workdir}",
            f"--network={profile.network_mode}",
            f"--memory={profile.cgroups_v2_memory_max_bytes}",
            f"--memory-swap={profile.cgroups_v2_memory_max_bytes}",
            f"--cpu-period={profile.cgroups_v2_cpu_period_us}",
            f"--cpu-quota={profile.cgroups_v2_cpu_quota_us}",
            f"--pids-limit={profile.cgroups_v2_pids_max}",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            f"--security-opt=seccomp={seccomp_arg}",
        ]
    )
    if profile.read_only_root:
        args.extend(["--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m"])
        for spec in extra_tmpfs or []:
            if not _SAFE_TMPFS_RE.fullmatch(spec):
                raise RuntimeSecurityError(f"Spécification tmpfs invalide : '{spec}'.")
            args.extend(["--tmpfs", spec])

    work_mount = _validate_bind_mount(workspace_work_dir, DEFAULT_CONTAINER_WORKDIR, mode="rw")
    args.extend(["-v", work_mount])
    for host_src, dest in extra_rw_mounts or []:
        args.extend(["-v", _validate_bind_mount(host_src, dest, mode="rw")])
    for host_src, dest in readonly_mounts or []:
        args.extend(["-v", _validate_bind_mount(host_src, dest, mode="ro")])

    for key, val in (env or {}).items():
        if not _SAFE_ENV_KEY_RE.fullmatch(key) or "\x00" in val or "\n" in val:
            raise RuntimeSecurityError(f"Variable d'environnement sandbox invalide : '{key}'.")
        args.extend(["-e", f"{key}={val}"])

    args.append(cleaned_image)
    if command:
        args.extend(command)
    return args


def probe_docker_image_present(image: str = DEFAULT_SANDBOX_IMAGE) -> bool:
    """Read-only check whether the hardened sandbox Docker image exists locally."""
    if not _SAFE_IMAGE_RE.fullmatch(image.strip()):
        return False
    docker_bin = shutil.which("docker")
    if docker_bin is None:
        return False
    try:
        proc = subprocess.run(
            [docker_bin, "image", "inspect", image.strip()],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def probe_host_sandbox_capabilities(
    *,
    docker_image: str = DEFAULT_SANDBOX_IMAGE,
    seccomp_profile_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only probe of host cgroups v2, docker, image, seccomp, systemd-run, and unshare."""
    cgroup_v2 = Path("/sys/fs/cgroup/cgroup.controllers").exists()
    docker_available = shutil.which("docker") is not None
    resolved_seccomp = resolve_seccomp_profile_path(seccomp_profile_path)
    return {
        "cgroup_v2_available": cgroup_v2,
        "docker_available": docker_available,
        "sandbox_image_present": (
            probe_docker_image_present(docker_image) if docker_available else False
        ),
        "seccomp_profile_present": resolved_seccomp.exists() and resolved_seccomp.is_file(),
        "seccomp_profile_path": str(resolved_seccomp),
        "systemd_run_available": shutil.which("systemd-run") is not None,
        "unshare_available": shutil.which("unshare") is not None,
    }
