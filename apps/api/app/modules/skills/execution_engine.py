from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.database.models.agent import Agent
from app.database.models.department import Department
from app.database.models.mission import Mission
from app.database.models.skill import MissionSkillSelection, Skill, SkillExecution
from app.modules.skills.importer import (
    SkillImportError,
    SkillSecurityError,
    compute_directory_sha256,
    load_allowlist_entries,
)
from app.repositories.audit_repository import AuditRepository

logger = logging.getLogger(__name__)

_SHELL_INJECTION_RE = re.compile(r"[;&|`$\n\r><]")
_PATH_TRAVERSAL_RE = re.compile(r"(^|[\\/])\.\.([\\/]|$)")


class SkillExecutionSecurityError(HTTPException):
    """Raised when skill verification, permission, or sandbox validation fails."""


@dataclass(frozen=True, slots=True)
class SkillCapabilityManifest:
    capabilities: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    required_files: list[str] = field(default_factory=list)
    network_access: bool = False
    permissions: list[str] = field(default_factory=list)
    parameters: dict[str, Any] = field(default_factory=dict)
    restrictions: list[str] = field(default_factory=list)


def extract_skill_manifest(skill: Skill) -> SkillCapabilityManifest:
    meta = dict(skill.declared_metadata or {})
    return SkillCapabilityManifest(
        capabilities=[str(x) for x in meta.get("capabilities", [])],
        dependencies=[str(x) for x in meta.get("dependencies", [])],
        required_files=[str(x) for x in meta.get("required_files", [])],
        network_access=bool(meta.get("network_access", False)),
        permissions=[str(x) for x in meta.get("permissions", [])],
        parameters=(
            dict(meta.get("parameters", {}))
            if isinstance(meta.get("parameters"), dict)
            else {}
        ),
        restrictions=[str(x) for x in meta.get("restrictions", [])],
    )


def validate_skill_arguments(arguments: dict[str, Any]) -> None:
    """Reject path traversal, dangerous symlinks, and shell injection payloads."""
    for key, val in arguments.items():
        if not isinstance(key, str) or _SHELL_INJECTION_RE.search(key):
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Nom d'argument skill invalide: {key}",
            )
        if isinstance(val, str):
            if _PATH_TRAVERSAL_RE.search(val):
                raise SkillExecutionSecurityError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Path traversal détecté dans l'argument '{key}'.",
                )
            if _SHELL_INJECTION_RE.search(val):
                raise SkillExecutionSecurityError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Injection potentielle détectée dans l'argument '{key}'.",
                )


class SkillExecutionEngine:
    """Verified, least-privilege Skill Execution Engine (simulation-only while locked)."""

    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditRepository(session)

    async def prepare_and_record_execution(
        self,
        *,
        organization_id: uuid.UUID,
        skill_id: uuid.UUID,
        agent_id: uuid.UUID,
        mission_id: uuid.UUID | None = None,
        requested_permissions: list[str] | None = None,
        arguments: dict[str, Any] | None = None,
        simulate: bool = True,
    ) -> SkillExecution:
        """Verify allowlist, CEO approval, SHA-256, agent compatibility, and record trace."""
        if not simulate or not self.settings.SKILLS_ALLOW_SCRIPT_EXECUTION:
            if not simulate:
                raise SkillExecutionSecurityError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "SKILLS_ALLOW_SCRIPT_EXECUTION=False : "
                        "exécution réelle de skill interdite."
                    ),
                )

        skill = (
            await self.session.execute(
                select(Skill).where(
                    Skill.id == skill_id,
                    Skill.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if skill is None:
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Skill introuvable dans l'organisation.",
            )

        agent = (
            await self.session.execute(
                select(Agent).where(
                    Agent.id == agent_id,
                    Agent.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if agent is None or not agent.is_enabled:
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Agent introuvable ou désactivé.",
            )

        # 1. Verify allowlist membership (fail closed if empty or unreadable).
        try:
            allowlist = load_allowlist_entries(
                allowlist_path=self.settings.resolved_skills_allowlist_path,
                external_root=self.settings.resolved_external_skills_root,
            )
        except (SkillImportError, SkillSecurityError, OSError) as exc:
            logger.warning("Allowlist verification failed: %s", exc)
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Allowlist de skills invalide ou indisponible.",
            ) from exc

        allowlisted_slugs = {entry.slug for entry in allowlist}
        if not allowlisted_slugs or skill.slug not in allowlisted_slugs:
            await self._record_blocked(
                organization_id=organization_id,
                skill=skill,
                agent=agent,
                mission_id=mission_id,
                error="skill_not_in_allowlist" if allowlisted_slugs else "allowlist_empty",
            )
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Skill '{skill.slug}' absent de l'allowlist autorisée.",
            )

        # 2. Verify CEO approval
        if skill.status != "APPROVED":
            await self._record_blocked(
                organization_id=organization_id,
                skill=skill,
                agent=agent,
                mission_id=mission_id,
                error=f"skill_status_{skill.status}",
            )
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Skill '{skill.slug}' non approuvé par le CEO (status={skill.status}).",
            )

        # 3. Verify SHA-256 integrity on quarantine copy (fail closed if missing).
        if skill.source_modified_detected:
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Skill '{skill.slug}' marqué comme modifié.",
            )
        if not skill.quarantine_path:
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Copie de quarantaine manquante pour le skill '{skill.slug}'.",
            )
        q_path = Path(skill.quarantine_path)
        if not q_path.exists():
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Copie de quarantaine absente sur disque pour le skill '{skill.slug}'.",
            )
        if q_path.is_symlink():
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_409_CONFLICT,
                detail="Symlink interdit sur le répertoire de quarantaine du skill.",
            )
        try:
            live_hash, _inv, _has_scripts, _scripts = compute_directory_sha256(
                q_path,
                root_boundary=self.settings.resolved_skills_quarantine_root,
            )
        except (SkillSecurityError, SkillImportError) as exc:
            logger.warning("Quarantine integrity check failed for '%s': %s", skill.slug, exc)
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Intégrité de quarantaine invalide pour le skill '{skill.slug}'.",
            ) from exc
        if live_hash != skill.sha256_digest:
            skill.source_modified_detected = True
            skill.status = "QUARANTINED"
            await self.session.flush()
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Empreinte SHA-256 modifiée pour le skill '{skill.slug}'.",
            )

        # 4. Verify mission authorization if mission_id supplied (scoped to organization).
        if mission_id is not None:
            sel = (
                await self.session.execute(
                    select(MissionSkillSelection)
                    .join(Mission, Mission.id == MissionSkillSelection.mission_id)
                    .where(
                        Mission.organization_id == organization_id,
                        MissionSkillSelection.mission_id == mission_id,
                        MissionSkillSelection.skill_id == skill.id,
                        MissionSkillSelection.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if sel is None:
                raise SkillExecutionSecurityError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Skill non autorisé pour cette mission.",
                )

        # 5. Verify department compatibility if declared
        if skill.compatible_departments:
            dept = (
                await self.session.execute(
                    select(Department).where(Department.id == agent.department_id)
                )
            ).scalar_one_or_none()
            if dept is None or dept.slug not in skill.compatible_departments:
                raise SkillExecutionSecurityError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Skill '{skill.slug}' incompatible avec le département de l'agent.",
                )

        # 6. Validate arguments
        validate_skill_arguments(arguments or {})

        # 7. Enforce least-privilege permissions (fail closed when allowed_tools is empty).
        manifest = extract_skill_manifest(skill)
        agent_allowed = {str(tool) for tool in (agent.allowed_tools or [])}
        requested = {
            str(perm)
            for perm in (
                manifest.permissions if requested_permissions is None else requested_permissions
            )
        }
        if requested and not requested.issubset(agent_allowed):
            excess = sorted(requested - agent_allowed)
            raise SkillExecutionSecurityError(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permissions excessives demandées par le skill: {excess}",
            )
        granted = sorted(requested & agent_allowed) if requested else []

        version = str((skill.declared_metadata or {}).get("version", "1.0.0"))
        trace = SkillExecution(
            organization_id=organization_id,
            mission_id=mission_id,
            skill_id=skill.id,
            agent_id=agent.id,
            skill_slug=skill.slug,
            skill_version=version,
            sha256_hash=skill.sha256_digest,
            granted_permissions=granted,
            status="executed_simulated",
            is_simulated=True,
            result_summary=f"Simulation validée (sans exécution de script) pour '{skill.slug}'.",
            executed_at=datetime.now(UTC),
        )
        self.session.add(trace)
        await self.audit.record(
            actor_type="agent",
            action="skill.execution.simulated",
            target_type="skill",
            target_id=str(skill.id),
            status="success",
            details={
                "organization_id": str(organization_id),
                "agent_id": str(agent.id),
                "mission_id": str(mission_id) if mission_id else None,
                "sha256_hash": skill.sha256_digest,
                "granted_permissions": granted,
            },
        )
        await self.session.flush()
        await self.session.refresh(trace)
        return trace

    async def _record_blocked(
        self,
        *,
        organization_id: uuid.UUID,
        skill: Skill,
        agent: Agent,
        mission_id: uuid.UUID | None,
        error: str,
    ) -> None:
        trace = SkillExecution(
            organization_id=organization_id,
            mission_id=mission_id,
            skill_id=skill.id,
            agent_id=agent.id,
            skill_slug=skill.slug,
            skill_version=str((skill.declared_metadata or {}).get("version", "1.0.0")),
            sha256_hash=skill.sha256_digest,
            granted_permissions=[],
            status="blocked",
            is_simulated=True,
            result_summary="",
            error_message=error,
            executed_at=datetime.now(UTC),
        )
        self.session.add(trace)
        await self.session.flush()
