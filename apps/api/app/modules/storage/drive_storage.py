"""Local-first deliverable storage with non-destructive rclone sync to Google Drive."""

from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from app.core.config import Settings
from app.core.logging import redact_text

SyncStatus = Literal["synced", "local_only", "sync_failed", "disabled"]
SubprocessFactory = Callable[..., Awaitable[Any]]

_SEGMENT_RE = re.compile(r"[^a-zA-Z0-9._-]+")
_ALLOWED_EXTENSIONS = frozenset(
    {
        ".md",
        ".txt",
        ".json",
        ".yaml",
        ".yml",
        ".csv",
        ".tsv",
        ".pdf",
        ".docx",
        ".xlsx",
        ".pptx",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".mp4",
        ".mov",
        ".mp3",
        ".wav",
        ".zip",
        ".html",
        ".xml",
        ".sql",
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".css",
        ".log",
    }
)
_SAFE_REMOTE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*:[a-zA-Z0-9_./ -]*$")


class DriveStorageError(ValueError):
    """Raised when deliverable storage violates containment, size, or policy rules."""


def sanitize_storage_segment(raw: str, *, fallback: str = "item") -> str:
    """Normalize a path segment into safe ASCII characters with no traversal."""
    cleaned = _SEGMENT_RE.sub("-", str(raw).strip()).strip(".-_")
    if not cleaned or cleaned in {".", ".."}:
        return fallback
    return cleaned[:80]


def sanitize_filename(raw: str) -> str:
    """Validate and normalize a deliverable filename with an allowlisted extension."""
    if not raw or "\x00" in raw:
        raise DriveStorageError("Nom de fichier invalide.")
    base = Path(raw.replace("\\", "/")).name.strip()
    if not base or base in {".", ".."} or base.startswith("."):
        raise DriveStorageError("Nom de fichier invalide ou caché interdit.")
    stem = sanitize_storage_segment(Path(base).stem, fallback="deliverable")
    suffix = Path(base).suffix.lower()
    if not suffix:
        suffix = ".txt"
    if suffix not in _ALLOWED_EXTENSIONS:
        raise DriveStorageError(f"Extension de fichier non autorisée : '{suffix}'.")
    return f"{stem}{suffix}"


def _validate_rclone_remote(remote: str) -> str:
    cleaned = remote.strip().rstrip("/")
    if not cleaned or cleaned.startswith("-") or not _SAFE_REMOTE_RE.fullmatch(cleaned):
        raise DriveStorageError(f"Remote rclone invalide : '{remote}'.")
    _, remote_path = cleaned.split(":", 1)
    if ".." in Path(remote_path).parts:
        raise DriveStorageError("Traversal interdit dans le remote rclone.")
    return cleaned


def _build_rclone_env() -> dict[str, str]:
    allowed_keys = ("HOME", "PATH", "LANG", "LC_ALL", "RCLONE_CONFIG", "TMPDIR", "XDG_CONFIG_HOME")
    return {k: v for k, v in os.environ.items() if k in allowed_keys}


@dataclass(frozen=True, slots=True)
class StoredDeliverableArtifact:
    """Metadata describing a locally persisted deliverable and its Drive sync outcome."""

    relative_path: str
    metadata_relative_path: str
    local_path: str
    rclone_remote_path: str | None
    sha256_digest: str
    size_bytes: int
    content_type: str
    sync_status: SyncStatus
    sync_error: str | None = None
    synced_at: str | None = None

    def to_metadata_dict(self) -> dict[str, Any]:
        return asdict(self)


class LocalRcloneDriveStorage:
    """Stores deliverable artifacts under a confined local folder and copies via rclone.

    Always uses non-destructive `rclone copyto` (never `sync --delete`) so remote
    Google Drive documents can never be removed accidentally.
    """

    def __init__(
        self,
        *,
        local_root: Path,
        rclone_remote: str = "gdrive:Documents/NexoraDoc",
        rclone_binary: str = "rclone",
        sync_enabled: bool = False,
        timeout_seconds: int = 60,
        max_file_bytes: int = 26_214_400,
        enabled: bool = True,
        subprocess_exec: SubprocessFactory = asyncio.create_subprocess_exec,
    ) -> None:
        self.local_root = Path(local_root).resolve()
        self.rclone_remote = _validate_rclone_remote(rclone_remote) if rclone_remote else ""
        self.rclone_binary = rclone_binary.strip() or "rclone"
        self.sync_enabled = bool(sync_enabled)
        self.timeout_seconds = max(5, int(timeout_seconds))
        self.max_file_bytes = max(1024, int(max_file_bytes))
        self.enabled = bool(enabled)
        self._subprocess_exec = subprocess_exec

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        subprocess_exec: SubprocessFactory = asyncio.create_subprocess_exec,
    ) -> LocalRcloneDriveStorage:
        return cls(
            local_root=settings.resolved_drive_local_root,
            rclone_remote=settings.DRIVE_RCLONE_REMOTE,
            rclone_binary=settings.DRIVE_RCLONE_BINARY,
            sync_enabled=settings.DRIVE_RCLONE_SYNC_ENABLED,
            timeout_seconds=settings.DRIVE_RCLONE_TIMEOUT_SECONDS,
            max_file_bytes=settings.DRIVE_MAX_FILE_BYTES,
            enabled=settings.DRIVE_STORAGE_BACKEND == "local_rclone",
            subprocess_exec=subprocess_exec,
        )

    def _assert_no_symlink_in_chain(self, candidate: Path) -> None:
        current = candidate
        while True:
            if current.is_symlink():
                raise DriveStorageError(f"Lien symbolique interdit : '{current.name}'.")
            if current == self.local_root or current.parent == current:
                break
            current = current.parent

    def _resolve_confined(self, relative_path: str) -> Path:
        if not relative_path or "\x00" in relative_path:
            raise DriveStorageError("Chemin relatif invalide.")
        rel = Path(relative_path)
        if rel.is_absolute() or ".." in rel.parts:
            raise DriveStorageError("Traversal ou chemin absolu interdit.")
        candidate = (self.local_root / rel).resolve(strict=False)
        if candidate == self.local_root or not candidate.is_relative_to(self.local_root):
            raise DriveStorageError("Accès hors du dossier NexoraDoc interdit.")
        self._assert_no_symlink_in_chain(self.local_root / rel)
        return candidate

    def resolve_local_artifact(self, relative_path: str) -> Path:
        """Resolve an existing local artifact strictly inside local_root."""
        if not self.enabled:
            raise DriveStorageError("Stockage Drive local désactivé.")
        target = self._resolve_confined(relative_path)
        if not target.exists() or not target.is_file():
            raise DriveStorageError("Livrable introuvable sur le stockage local.")
        return target

    async def store_bytes(
        self,
        *,
        organization_slug: str,
        mission_id: uuid.UUID,
        deliverable_id: uuid.UUID,
        filename: str,
        data: bytes,
        title: str,
        deliverable_type: str,
        content_type: str | None = None,
        sync_now: bool = True,
    ) -> StoredDeliverableArtifact:
        """Atomically persist bytes + JSON sidecar locally and optionally copy via rclone."""
        if not self.enabled:
            raise DriveStorageError(
                "Stockage Drive désactivé (DRIVE_STORAGE_BACKEND=disabled)."
            )
        if len(data) > self.max_file_bytes:
            raise DriveStorageError(
                f"Taille du fichier ({len(data)} octets) supérieure au plafond "
                f"({self.max_file_bytes} octets)."
            )
        if self.local_root.is_symlink():
            raise DriveStorageError("Le dossier racine NexoraDoc ne peut pas être un symlink.")
        self.local_root.mkdir(parents=True, exist_ok=True)

        safe_org = sanitize_storage_segment(organization_slug, fallback="org")
        safe_name = sanitize_filename(filename)
        stored_name = f"{deliverable_id.hex[:12]}-{safe_name}"
        rel_path = f"{safe_org}/missions/{mission_id}/{stored_name}"
        meta_rel_path = f"{rel_path}.meta.json"

        target_path = self._resolve_confined(rel_path)
        meta_path = self._resolve_confined(meta_rel_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)

        sha256_digest = hashlib.sha256(data).hexdigest()
        guessed_type, _ = mimetypes.guess_type(safe_name)
        resolved_content_type = (
            (content_type or "").strip()[:120]
            or guessed_type
            or "application/octet-stream"
        )

        self._atomic_write(target_path, data)
        sidecar = {
            "deliverable_id": str(deliverable_id),
            "mission_id": str(mission_id),
            "organization_slug": safe_org,
            "title": title,
            "deliverable_type": deliverable_type,
            "filename": safe_name,
            "content_type": resolved_content_type,
            "size_bytes": len(data),
            "sha256_digest": sha256_digest,
            "relative_path": rel_path,
            "stored_at": datetime.now(UTC).isoformat(),
        }
        self._atomic_write(
            meta_path,
            json.dumps(sidecar, indent=2, ensure_ascii=False).encode("utf-8"),
        )

        remote_path = f"{self.rclone_remote}/{rel_path}" if self.rclone_remote else None
        if not sync_now or not self.sync_enabled or not self.rclone_remote:
            status: SyncStatus = "local_only" if self.sync_enabled else "disabled"
            return StoredDeliverableArtifact(
                relative_path=rel_path,
                metadata_relative_path=meta_rel_path,
                local_path=str(target_path),
                rclone_remote_path=remote_path,
                sha256_digest=sha256_digest,
                size_bytes=len(data),
                content_type=resolved_content_type,
                sync_status=status,
            )

        sync_status, sync_error, synced_at = await self._copy_pair_to_remote(
            local_file=target_path,
            local_meta=meta_path,
            relative_path=rel_path,
            meta_relative_path=meta_rel_path,
        )
        return StoredDeliverableArtifact(
            relative_path=rel_path,
            metadata_relative_path=meta_rel_path,
            local_path=str(target_path),
            rclone_remote_path=remote_path,
            sha256_digest=sha256_digest,
            size_bytes=len(data),
            content_type=resolved_content_type,
            sync_status=sync_status,
            sync_error=sync_error,
            synced_at=synced_at,
        )

    async def sync_existing(
        self,
        *,
        relative_path: str,
        metadata_relative_path: str | None = None,
    ) -> dict[str, Any]:
        """Retry non-destructive `rclone copyto` for an existing local artifact."""
        if not self.enabled:
            raise DriveStorageError("Stockage Drive local désactivé.")
        if not self.sync_enabled or not self.rclone_remote:
            raise DriveStorageError("Synchronisation rclone désactivée.")
        local_file = self.resolve_local_artifact(relative_path)
        meta_rel = metadata_relative_path or f"{relative_path}.meta.json"
        local_meta = self._resolve_confined(meta_rel)
        sync_status, sync_error, synced_at = await self._copy_pair_to_remote(
            local_file=local_file,
            local_meta=local_meta if local_meta.is_file() else None,
            relative_path=relative_path,
            meta_relative_path=meta_rel,
        )
        return {
            "sync_status": sync_status,
            "sync_error": sync_error,
            "synced_at": synced_at,
            "rclone_remote_path": f"{self.rclone_remote}/{relative_path}",
        }

    async def _copy_pair_to_remote(
        self,
        *,
        local_file: Path,
        local_meta: Path | None,
        relative_path: str,
        meta_relative_path: str,
    ) -> tuple[SyncStatus, str | None, str | None]:
        pairs = [(local_file, f"{self.rclone_remote}/{relative_path}")]
        if local_meta is not None and local_meta.is_file():
            pairs.append((local_meta, f"{self.rclone_remote}/{meta_relative_path}"))
        for src, dst in pairs:
            ok, err = await self._run_rclone_copyto(src, dst)
            if not ok:
                return "sync_failed", err, None
        return "synced", None, datetime.now(UTC).isoformat()

    async def _run_rclone_copyto(self, src: Path, dst: str) -> tuple[bool, str | None]:
        argv = [
            self.rclone_binary,
            "copyto",
            "--no-traverse",
            "--",
            str(src),
            dst,
        ]
        try:
            proc = await self._subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=_build_rclone_env(),
            )
            try:
                _, stderr_bytes = await asyncio.wait_for(
                    proc.communicate(), timeout=self.timeout_seconds
                )
            except TimeoutError:
                proc.kill()
                await proc.wait()
                return False, f"rclone copyto timeout after {self.timeout_seconds}s."
        except OSError as exc:
            return False, redact_text(str(exc))[:300]

        if proc.returncode != 0:
            err_text = (stderr_bytes or b"").decode("utf-8", errors="replace").strip()
            return (
                False,
                redact_text(err_text)[:300] or f"rclone exited with code {proc.returncode}.",
            )
        return True, None

    @staticmethod
    def _atomic_write(target: Path, payload: bytes) -> None:
        fd, tmp_name = tempfile.mkstemp(prefix=".nexora-", dir=str(target.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_path, 0o640)
            os.replace(tmp_path, target)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def get_read_only_status(self) -> dict[str, Any]:
        """Return safe read-only storage telemetry without leaking credentials."""
        root_exists = self.local_root.exists() and self.local_root.is_dir()
        root_writable = root_exists and os.access(self.local_root, os.W_OK)
        rclone_resolved = shutil.which(self.rclone_binary)
        remote_name = self.rclone_remote.split(":", 1)[0] if ":" in self.rclone_remote else ""
        return {
            "backend": "local_rclone" if self.enabled else "disabled",
            "local_root": str(self.local_root),
            "local_root_exists": root_exists,
            "local_root_writable": root_writable,
            "rclone_available": rclone_resolved is not None,
            "rclone_sync_enabled": self.sync_enabled,
            "rclone_remote_name": remote_name,
            "rclone_remote": self.rclone_remote,
            "max_file_bytes": self.max_file_bytes,
            "sync_mode": "copyto_non_destructive",
        }
