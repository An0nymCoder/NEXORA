from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.modules.runtime.security import RuntimeSecurityError, validate_workspace_path


@dataclass(frozen=True)
class MissionWorkspace:
    """Isolated per-mission directory structure managed by NEXORA."""

    mission_id: uuid.UUID
    root_dir: Path
    work_dir: Path
    context_dir: Path
    instructions_dir: Path
    skills_dir: Path
    deliverables_dir: Path
    logs_dir: Path


class MissionWorkspaceManager:
    """Creates, validates, and inspects isolated per-mission runtime workspaces."""

    def __init__(self, workspaces_root: Path) -> None:
        self.workspaces_root = workspaces_root.resolve()

    def prepare_workspace(
        self,
        *,
        mission_id: uuid.UUID,
        agent_slug: str,
        agent_instructions: str,
        mission_context: dict[str, Any],
        approved_skill_names: list[str] | None = None,
    ) -> MissionWorkspace:
        """Create or update an isolated workspace directory strictly inside workspaces_root."""
        if not agent_slug or "/" in agent_slug or "\\" in agent_slug or ".." in agent_slug:
            raise RuntimeSecurityError(f"Invalid agent slug for workspace: '{agent_slug}'")

        self.workspaces_root.mkdir(parents=True, exist_ok=True)
        mission_root = validate_workspace_path(
            self.workspaces_root / str(mission_id),
            self.workspaces_root,
        )

        work_dir = mission_root / "work"
        context_dir = mission_root / "context"
        instructions_dir = mission_root / "instructions"
        skills_dir = mission_root / ".agents" / "skills"
        deliverables_dir = mission_root / "deliverables"
        logs_dir = mission_root / "logs"

        for directory in (
            mission_root,
            work_dir,
            context_dir,
            instructions_dir,
            skills_dir,
            deliverables_dir,
            logs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
            if directory.is_symlink():
                raise RuntimeSecurityError(f"Symlink detected in workspace directory: {directory}")

        context_payload = {
            "mission_id": str(mission_id),
            "agent_slug": agent_slug,
            "approved_skill_names": list(approved_skill_names or []),
            "context": mission_context,
        }
        (context_dir / "mission_context.json").write_text(
            json.dumps(context_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (instructions_dir / "agent_instructions.md").write_text(
            agent_instructions.strip() + "\n",
            encoding="utf-8",
        )

        return MissionWorkspace(
            mission_id=mission_id,
            root_dir=mission_root,
            work_dir=work_dir,
            context_dir=context_dir,
            instructions_dir=instructions_dir,
            skills_dir=skills_dir,
            deliverables_dir=deliverables_dir,
            logs_dir=logs_dir,
        )

    def resolve_safe_file(self, workspace: MissionWorkspace, relative_path: str) -> Path:
        """Resolve a deliverable or context file strictly inside the mission workspace."""
        candidate = (workspace.root_dir / relative_path).resolve(strict=False)
        if not candidate.is_relative_to(workspace.root_dir):
            raise RuntimeSecurityError(
                f"Attempted path escape outside mission workspace: '{relative_path}'"
            )
        return candidate

    def list_deliverables(self, workspace: MissionWorkspace) -> list[str]:
        """List non-symlink relative paths produced under the deliverables directory."""
        if not workspace.deliverables_dir.exists():
            return []
        found: list[str] = []
        for path in sorted(workspace.deliverables_dir.rglob("*")):
            if path.is_symlink():
                continue
            if path.is_file():
                found.append(str(path.relative_to(workspace.root_dir)))
        return found
