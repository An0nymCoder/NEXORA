"""Tests for Docker sandbox wiring, Lot 1 readiness manifest, and local+rclone Drive storage."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from phase5_utils import ceo_headers, create_mission

from app.core.config import Settings, get_settings
from app.modules.runtime.antigravity_adapter import AntigravityRuntimeAdapter
from app.modules.runtime.lifecycle import ResourceLimits
from app.modules.runtime.sandbox_profile import (
    build_docker_sandbox_args,
    build_sandbox_profile,
    resolve_seccomp_profile_path,
)
from app.modules.runtime.security import RuntimeSecurityError
from app.modules.runtime.workspace import MissionWorkspaceManager
from app.modules.storage.drive_storage import (
    DriveStorageError,
    LocalRcloneDriveStorage,
    sanitize_filename,
)
from app.schemas.runtime import RuntimeInstructionRequest

REPO_ROOT = Path(__file__).resolve().parents[3]


class _FakeStream:
    def __init__(self, lines: list[bytes]) -> None:
        self._lines = list(lines)

    async def readline(self) -> bytes:
        if not self._lines:
            return b""
        return self._lines.pop(0)


class _FakeProcess:
    def __init__(
        self,
        *,
        stdout_lines: list[bytes] | None = None,
        stderr_bytes: bytes = b"",
        returncode: int = 0,
    ) -> None:
        self.stdout = _FakeStream(stdout_lines or [])
        self.stderr = _FakeStream([stderr_bytes] if stderr_bytes else [])
        self._stderr_bytes = stderr_bytes
        self.returncode: int | None = None
        self._final_rc = returncode
        self.pid = 424242
        self.killed = False

    async def wait(self) -> int:
        self.returncode = self._final_rc
        return self._final_rc

    async def communicate(self) -> tuple[bytes, bytes]:
        self.returncode = self._final_rc
        return b"", self._stderr_bytes

    def terminate(self) -> None:
        self.returncode = -15

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


def test_docker_sandbox_args_validation_and_hardening(tmp_path: Path) -> None:
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    seccomp = resolve_seccomp_profile_path()
    assert seccomp.is_file()

    limits = ResourceLimits(max_duration_seconds=45, max_memory_mb=384, max_processes=12)
    profile = build_sandbox_profile(limits, seccomp_profile_path=seccomp)
    args = build_docker_sandbox_args(
        profile=profile,
        workspace_work_dir=work_dir,
        image="nexora-runtime-sandbox:local",
        seccomp_profile_path=seccomp,
        container_name="nexora-rt-test123",
        user="10001:10001",
        env={"HOME": "/workspace/runtime/.home"},
        command=["python3", "-c", "print('ok')"],
    )
    assert args[:3] == ["docker", "run", "--rm"]
    assert "--name" in args and "nexora-rt-test123" in args
    assert "--user=10001:10001" in args
    assert "--network=none" in args
    assert "--cap-drop=ALL" in args
    assert "--read-only" in args
    assert f"--security-opt=seccomp={seccomp}" in args
    assert args[-4:] == ["nexora-runtime-sandbox:local", "python3", "-c", "print('ok')"]

    # Reject root user
    with pytest.raises(RuntimeSecurityError, match="root"):
        build_docker_sandbox_args(
            profile=profile,
            workspace_work_dir=work_dir,
            seccomp_profile_path=seccomp,
            user="0:0",
        )

    # Reject non-none network mode
    with pytest.raises(RuntimeSecurityError, match="réseau"):
        build_sandbox_profile(limits, network_mode="bridge")

    # Reject symlink workspace mount
    link = tmp_path / "ws_link"
    link.symlink_to(work_dir)
    with pytest.raises(RuntimeSecurityError, match="symlink"):
        build_docker_sandbox_args(
            profile=profile,
            workspace_work_dir=link,
            seccomp_profile_path=seccomp,
        )

    # Reject unsafe image option injection
    with pytest.raises(RuntimeSecurityError, match="Image Docker"):
        build_docker_sandbox_args(
            profile=profile,
            workspace_work_dir=work_dir,
            image="--privileged",
            seccomp_profile_path=seccomp,
        )


@pytest.mark.asyncio
async def test_antigravity_adapter_docker_sandbox_mode_wraps_argv(tmp_path: Path) -> None:
    root = tmp_path / "workspaces"
    mgr = MissionWorkspaceManager(root)
    ws = mgr.prepare_workspace(
        mission_id=uuid.uuid4(),
        agent_slug="moussa",
        agent_instructions="Test",
        mission_context={"title": "Demo"},
    )
    seccomp = resolve_seccomp_profile_path()
    captured: list[tuple[tuple[str, ...], dict[str, Any]]] = []

    async def fake_exec(*argv: str, **kwargs: Any) -> _FakeProcess:
        captured.append((argv, kwargs))
        return _FakeProcess(
            stdout_lines=[
                (
                    json.dumps(
                        {
                            "event": "init",
                            "session_id": "dock-1",
                            "init": {"permission_mode": "strict", "sandbox_enforced": True},
                        }
                    )
                    + "\n"
                ).encode(),
                (
                    json.dumps(
                        {
                            "event": "result",
                            "result": {
                                "status": "SUCCESS",
                                "response": "SANDBOX_OK",
                            },
                        }
                    )
                    + "\n"
                ).encode(),
            ]
        )

    adapter = AntigravityRuntimeAdapter(
        workspaces_root=root,
        subprocess_exec=fake_exec,
        require_existing_binary=False,
        sandbox_mode="docker",
        docker_image="nexora-runtime-sandbox:local",
        seccomp_profile_path=seccomp,
        container_user="10001:10001",
    )
    req = RuntimeInstructionRequest(prompt="Planifier", workspace_path=ws.root_dir)
    res = await adapter.run(req)
    assert res.status == "completed", f"{res.error_code}: {res.error_message}"
    assert res.sandbox_enforced is True
    assert res.response_text == "SANDBOX_OK"

    argv = list(captured[0][0])
    assert argv[:2] == ["docker", "run"]
    assert "--network=none" in argv
    assert "--cap-drop=ALL" in argv
    assert "--user=10001:10001" in argv
    assert "/usr/local/libexec/agy/agy:/usr/local/libexec/agy/agy:ro" in argv
    assert "/workspace/work" in argv
    assert "preexec_fn" not in captured[0][1]


def test_settings_validate_sandbox_and_drive_config() -> None:
    s = get_settings()
    assert s.RUNTIME_SANDBOX_MODE == "docker"
    assert s.RUNTIME_SANDBOX_NETWORK_MODE == "none"
    assert s.ANTIGRAVITY_PLANNING_ENABLED is False
    assert s.ANTIGRAVITY_RUNTIME_ENABLED is False
    assert s.SKILLS_ALLOW_SCRIPT_EXECUTION is False

    base_kwargs = {
        "APP_ENV": "test",
        "DATABASE_URL": "postgresql+asyncpg://u:p@127.0.0.1:5432/db",
        "REDIS_URL": "redis://127.0.0.1:6379/15",
        "JWT_SECRET_KEY": "a" * 40,
        "CEO_EMAIL": "ceo@example.com",
        "CEO_INITIAL_PASSWORD": "StrongTestPassword123!",
    }
    with pytest.raises(ValueError, match="root"):
        Settings(**base_kwargs, RUNTIME_DOCKER_USER="0:1000")
    with pytest.raises(ValueError, match="Traversal"):
        Settings(**base_kwargs, DRIVE_RCLONE_REMOTE="gdrive:Documents/../secret")
    with pytest.raises(ValueError, match="Image Docker"):
        Settings(**base_kwargs, RUNTIME_DOCKER_IMAGE="-badimage")


@pytest.mark.asyncio
async def test_local_rclone_drive_storage_store_sync_and_failures(tmp_path: Path) -> None:
    local_root = tmp_path / "NexoraDoc"
    calls: list[list[str]] = []

    async def ok_rclone(*argv: str, **_kwargs: Any) -> _FakeProcess:
        calls.append(list(argv))
        return _FakeProcess(returncode=0)

    storage = LocalRcloneDriveStorage(
        local_root=local_root,
        rclone_remote="gdrive:Documents/NexoraDoc",
        sync_enabled=True,
        enabled=True,
        subprocess_exec=ok_rclone,
    )
    payload = b"# Spec technique\n\nContenu valide."
    mission_id = uuid.uuid4()
    deliv_id = uuid.uuid4()
    artifact = await storage.store_bytes(
        organization_slug="nexora",
        mission_id=mission_id,
        deliverable_id=deliv_id,
        filename="../report final!.md",
        data=payload,
        title="Spec technique",
        deliverable_type="document",
    )
    assert artifact.sync_status == "synced"
    assert artifact.sha256_digest == hashlib.sha256(payload).hexdigest()
    assert Path(artifact.local_path).read_bytes() == payload
    meta_path = local_root / artifact.metadata_relative_path
    assert meta_path.is_file()
    # Non-destructive copyto only (never sync --delete)
    assert len(calls) == 2
    assert all(cmd[1] == "copyto" and "sync" not in cmd and "--delete" not in cmd for cmd in calls)

    # Filename allowlist and traversal guards
    with pytest.raises(DriveStorageError, match="Extension"):
        sanitize_filename("payload.exe")
    with pytest.raises(DriveStorageError):
        storage.resolve_local_artifact("../outside.txt")

    # Symlink escape blocked
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("nope", encoding="utf-8")
    evil_link = local_root / "link.txt"
    evil_link.symlink_to(secret_file)
    with pytest.raises(DriveStorageError, match="symlink|symbolique|hors"):
        storage.resolve_local_artifact("link.txt")

    # Failure preserves local file and reports sync_failed
    async def fail_rclone(*_argv: str, **_kwargs: Any) -> _FakeProcess:
        return _FakeProcess(stderr_bytes=b"network unreachable", returncode=1)

    fail_storage = LocalRcloneDriveStorage(
        local_root=local_root,
        rclone_remote="gdrive:Documents/NexoraDoc",
        sync_enabled=True,
        enabled=True,
        subprocess_exec=fail_rclone,
    )
    failed_artifact = await fail_storage.store_bytes(
        organization_slug="nexora",
        mission_id=mission_id,
        deliverable_id=uuid.uuid4(),
        filename="notes.txt",
        data=b"keep me locally",
        title="Notes",
        deliverable_type="file",
    )
    assert failed_artifact.sync_status == "sync_failed"
    assert Path(failed_artifact.local_path).read_bytes() == b"keep me locally"
    assert failed_artifact.sync_error is not None

    # Timeout reports sync_failed cleanly
    async def slow_rclone(*_argv: str, **_kwargs: Any) -> Any:
        class _SlowProc:
            returncode = None

            async def communicate(self) -> tuple[bytes, bytes]:
                await asyncio.sleep(2.0)
                return b"", b""

            def kill(self) -> None:
                self.returncode = -9

            async def wait(self) -> int:
                return -9

        return _SlowProc()

    timeout_storage = LocalRcloneDriveStorage(
        local_root=local_root,
        rclone_remote="gdrive:Documents/NexoraDoc",
        sync_enabled=True,
        timeout_seconds=1,
        enabled=True,
        subprocess_exec=slow_rclone,
    )
    timeout_storage.timeout_seconds = 0.05  # type: ignore[assignment]
    timed_out = await timeout_storage.store_bytes(
        organization_slug="nexora",
        mission_id=mission_id,
        deliverable_id=uuid.uuid4(),
        filename="slow.txt",
        data=b"timeout safe",
        title="Slow",
        deliverable_type="file",
    )
    assert timed_out.sync_status == "sync_failed"
    assert "timeout" in (timed_out.sync_error or "").lower()


@pytest.mark.asyncio
async def test_execution_api_runtime_status_and_deliverable_store(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    rt_resp = await api_client.get("/api/v1/runtime/status", headers=headers)
    assert rt_resp.status_code == 200
    rt_data = rt_resp.json()
    assert rt_data["runtime_enabled"] is False
    assert rt_data["sandbox_mode"] == "docker"
    assert rt_data["sandbox_network_mode"] == "none"
    assert rt_data["lot_1_agents"] == [
        "awa",
        "moussa",
        "software-analyst",
        "software-developer",
        "qa-engineer",
    ]

    # Configure isolated local_rclone storage (sync off during test)
    settings = get_settings()
    monkeypatch.setattr(settings, "DRIVE_STORAGE_BACKEND", "local_rclone")
    monkeypatch.setattr(settings, "DRIVE_LOCAL_ROOT", str(tmp_path / "NexoraDoc"))
    monkeypatch.setattr(settings, "DRIVE_RCLONE_SYNC_ENABLED", False)

    st_resp = await api_client.get("/api/v1/execution/storage/status", headers=headers)
    assert st_resp.status_code == 200
    assert st_resp.json()["backend"] == "local_rclone"
    assert st_resp.json()["sync_mode"] == "copyto_non_destructive"

    created = await create_mission(
        api_client,
        headers,
        title="Mission stockage NexoraDoc",
    )
    mission_id = created["id"]

    b64_content = base64.b64encode(b"# Livrable\nOK").decode("ascii")
    store_resp = await api_client.post(
        f"/api/v1/execution/missions/{mission_id}/deliverables/store",
        headers=headers,
        json={
            "deliverable_type": "document",
            "title": "Architecture NexoraDoc",
            "filename": "architecture.md",
            "content_base64": b64_content,
            "content_summary": "Document stocké localement",
            "sync_now": False,
        },
    )
    assert store_resp.status_code == 200, store_resp.text
    item = store_resp.json()
    assert item["resource_uri"] is None
    assert item["sha256_digest"] == hashlib.sha256(b"# Livrable\nOK").hexdigest()
    assert item["payload_json"]["storage"]["sync_status"] == "disabled"
    rel_path = item["payload_json"]["storage"]["relative_path"]
    assert (tmp_path / "NexoraDoc" / rel_path).is_file()

    # Manifest verification
    manifest = json.loads(
        (REPO_ROOT / "infrastructure" / "activation" / "lot1_development.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["auto_activate"] is False
    assert [a["slug"] for a in manifest["agents"]] == rt_data["lot_1_agents"]
