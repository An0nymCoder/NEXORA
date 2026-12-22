from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.database.models.agent import Agent
from app.database.models.mission import Mission
from app.database.models.runtime_session import RuntimeSession
from app.database.models.user import User
from app.modules.events.event_manager import persist_event
from app.modules.phase5.access import assert_org_access
from app.modules.runtime.lifecycle import (
    TERMINAL_RUNTIME_STATES,
    ResourceLimits,
    validate_runtime_transition,
)
from app.modules.runtime.process_supervisor import ProcessSupervisor, SupervisedProcessRecord
from app.modules.runtime.sandbox_profile import (
    SandboxProfile,
    build_docker_sandbox_args,
    build_sandbox_profile,
)
from app.modules.runtime.security import (
    RuntimeSecurityError,
    build_sanitized_subprocess_env,
    validate_binary_path,
    validate_workspace_path,
)
from app.modules.runtime.workspace import MissionWorkspace, MissionWorkspaceManager
from app.repositories.audit_repository import AuditRepository


@dataclass(slots=True)
class ManagedSessionContext:
    session_record: RuntimeSession
    workspace: MissionWorkspace
    limits: ResourceLimits
    sanitized_env: dict[str, str]


class RuntimeManager:
    """Central Antigravity runtime session & process lifecycle manager.

    Coordinates session preparation, permission/isolation validation, supervised
    start/pause/resume/terminate, heartbeat & resource monitoring, and cleanup.
    """

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        supervisor: ProcessSupervisor | None = None,
        workspace_manager: MissionWorkspaceManager | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.supervisor = supervisor or ProcessSupervisor()
        self.workspaces = workspace_manager or MissionWorkspaceManager(
            settings.resolved_workspaces_root
        )
        self.audit = AuditRepository(session)

    def default_limits(self, *, max_budget_usd: float = 0.0) -> ResourceLimits:
        return ResourceLimits(
            max_duration_seconds=self.settings.RUNTIME_DEFAULT_TIMEOUT_SECONDS,
            max_memory_mb=self.settings.RUNTIME_MAX_MEMORY_MB,
            max_processes=self.settings.RUNTIME_MAX_PROCESSES,
            max_output_bytes=self.settings.RUNTIME_MAX_OUTPUT_BYTES,
            max_retries=self.settings.RUNTIME_MAX_RETRIES,
            max_budget_usd=max_budget_usd,
            max_idle_seconds=self.settings.RUNTIME_MAX_IDLE_SECONDS,
        )

    async def prepare_session(
        self,
        *,
        organization_id: uuid.UUID,
        agent_slug: str,
        mission_id: uuid.UUID | None = None,
        conversation_id: uuid.UUID | None = None,
        started_by_user_id: uuid.UUID | None = None,
        is_simulated: bool = True,
        approved_skill_names: list[str] | None = None,
        limits: ResourceLimits | None = None,
    ) -> ManagedSessionContext:
        """Identify agent, build isolated workspace, sanitize env, and persist CREATED session."""
        agent = (
            await self.session.execute(
                select(Agent).where(
                    Agent.organization_id == organization_id,
                    Agent.slug == agent_slug,
                )
            )
        ).scalar_one_or_none()
        if agent is None:
            raise RuntimeSecurityError(
                f"Agent '{agent_slug}' introuvable dans l'organisation."
            )

        mission_context: dict[str, Any] = {}
        workspace_key = mission_id or uuid.uuid4()
        if mission_id is not None:
            mission = (
                await self.session.execute(
                    select(Mission).where(
                        Mission.id == mission_id,
                        Mission.organization_id == organization_id,
                    )
                )
            ).scalar_one_or_none()
            if mission is None:
                raise RuntimeSecurityError("Mission introuvable dans l'organisation.")
            mission_context = {
                "title": mission.title,
                "objective": mission.objective,
                "priority": mission.priority,
                "status": mission.status,
                "expected_deliverables": list(mission.expected_deliverables or []),
            }

        instructions = (
            f"# Agent {agent.display_name} ({agent.slug})\n\n"
            f"Rôle : {agent.role_title}\n"
            f"Mission : {agent.mission}\n"
            f"Exclusions : {', '.join(agent.exclusions or [])}\n"
        )
        workspace = self.workspaces.prepare_workspace(
            mission_id=workspace_key,
            agent_slug=agent.slug,
            agent_instructions=instructions,
            mission_context=mission_context,
            approved_skill_names=approved_skill_names or [],
        )
        effective_limits = limits or self.default_limits()
        sandbox_profile = build_sandbox_profile(
            effective_limits,
            seccomp_profile_path=self.settings.resolved_seccomp_profile_path,
            network_mode=self.settings.RUNTIME_SANDBOX_NETWORK_MODE,
        )
        sanitized_env = build_sanitized_subprocess_env()
        sanitized_env.update(
            {
                "HOME": str(workspace.root_dir / ".home"),
                "XDG_CONFIG_HOME": str(workspace.root_dir / ".config"),
                "XDG_CACHE_HOME": str(workspace.root_dir / ".cache"),
                "TMPDIR": str(workspace.root_dir / ".tmp"),
                "NEXORA_ORG_ID": str(organization_id),
                "NEXORA_AGENT_SLUG": agent.slug,
                "NEXORA_WORKSPACE": str(workspace.work_dir),
            }
        )
        limits_payload = effective_limits.to_dict()
        limits_payload["sandbox_mode"] = self.settings.RUNTIME_SANDBOX_MODE
        limits_payload["docker_image"] = self.settings.RUNTIME_DOCKER_IMAGE
        limits_payload["docker_user"] = self.settings.RUNTIME_DOCKER_USER
        limits_payload["sandbox_profile"] = sandbox_profile.to_dict()

        record = RuntimeSession(
            organization_id=organization_id,
            mission_id=mission_id,
            conversation_id=conversation_id,
            started_by_user_id=started_by_user_id,
            runtime_name="fake_agent_runtime" if is_simulated else "antigravity_cli",
            adapter_kind="fake" if is_simulated else "antigravity_cli",
            is_simulated=is_simulated,
            binary_path=None if is_simulated else self.settings.ANTIGRAVITY_BINARY_PATH,
            agent_slug=agent.slug,
            workspace_path=str(workspace.root_dir),
            status="pending",
            lifecycle_state="CREATED",
            sandbox_enabled=True,
            tool_permission_mode=self.settings.RUNTIME_REQUIRED_TOOL_PERMISSION,
            resource_limits=limits_payload,
            resource_usage={},
        )
        self.session.add(record)
        await self.session.flush()
        await self.session.refresh(record)

        self.supervisor.register(
            session_id=record.id,
            organization_id=organization_id,
            agent_slug=agent.slug,
            limits=effective_limits,
            is_simulated=is_simulated,
        )
        return ManagedSessionContext(
            session_record=record,
            workspace=workspace,
            limits=effective_limits,
            sanitized_env=sanitized_env,
        )

    def build_docker_command(
        self,
        *,
        session_id: uuid.UUID,
        workspace: MissionWorkspace,
        limits: ResourceLimits,
        command: list[str] | None = None,
        readonly_mounts: list[tuple[Path, str]] | None = None,
    ) -> list[str]:
        """Build hardened Docker sandbox argv derived from session limits and settings."""
        seccomp_path = self.settings.resolved_seccomp_profile_path
        profile: SandboxProfile = build_sandbox_profile(
            limits,
            seccomp_profile_path=seccomp_path,
            network_mode=self.settings.RUNTIME_SANDBOX_NETWORK_MODE,
        )
        return build_docker_sandbox_args(
            profile=profile,
            workspace_work_dir=workspace.work_dir,
            image=self.settings.RUNTIME_DOCKER_IMAGE,
            seccomp_profile_path=seccomp_path,
            readonly_mounts=readonly_mounts,
            container_name=f"nexora-rt-{session_id.hex[:16]}",
            user=self.settings.RUNTIME_DOCKER_USER,
            command=command,
        )

    async def validate_session(
        self,
        session_id: uuid.UUID,
        *,
        organization_id: uuid.UUID | None = None,
        actor: User | None = None,
    ) -> RuntimeSession:
        """Validate workspace containment, permissions, binary integrity, and execution policy."""
        record = await self._load_session(
            session_id, organization_id=organization_id, actor=actor
        )
        self._transition_record(record, "VALIDATING")

        agent = (
            await self.session.execute(
                select(Agent).where(
                    Agent.organization_id == record.organization_id,
                    Agent.slug == record.agent_slug,
                )
            )
        ).scalar_one_or_none()
        if agent is None or not agent.is_enabled:
            self._transition_record(record, "FAILED", reason="agent_inactive_or_missing")
            await self.session.flush()
            raise RuntimeSecurityError("Agent désactivé ou introuvable.")

        if not record.is_simulated:
            if not self.settings.ANTIGRAVITY_RUNTIME_ENABLED:
                self._transition_record(record, "FAILED", reason="runtime_disabled_by_policy")
                await self.session.flush()
                raise RuntimeSecurityError(
                    "ANTIGRAVITY_RUNTIME_ENABLED=false : exécution réelle verrouillée."
                )
            if not agent.is_executable:
                self._transition_record(record, "FAILED", reason="agent_not_executable")
                await self.session.flush()
                raise RuntimeSecurityError(
                    f"Agent '{agent.slug}' a is_executable=False : exécution réelle interdite."
                )
            validate_binary_path(self.settings.ANTIGRAVITY_BINARY_PATH)

        validate_workspace_path(Path(record.workspace_path), self.workspaces.workspaces_root)
        if record.tool_permission_mode != "strict":
            self._transition_record(record, "FAILED", reason="tool_permission_not_strict")
            await self.session.flush()
            raise RuntimeSecurityError("Seul le mode tool_permission='strict' est autorisé.")

        self._transition_record(record, "READY")
        await self.session.flush()
        return record

    async def start_agent(
        self,
        session_id: uuid.UUID,
        *,
        pid: int | None = None,
        organization_id: uuid.UUID | None = None,
        actor: User | None = None,
    ) -> RuntimeSession:
        """Transition READY -> STARTING -> RUNNING (never launches real CLI when disabled)."""
        record = await self._load_session(
            session_id, organization_id=organization_id, actor=actor
        )
        if not record.is_simulated:
            if not self.settings.ANTIGRAVITY_RUNTIME_ENABLED:
                raise RuntimeSecurityError(
                    "Démarrage réel bloqué : ANTIGRAVITY_RUNTIME_ENABLED=false."
                )
            agent = (
                await self.session.execute(
                    select(Agent).where(
                        Agent.organization_id == record.organization_id,
                        Agent.slug == record.agent_slug,
                    )
                )
            ).scalar_one_or_none()
            if agent is None or not agent.is_enabled or not agent.is_executable:
                raise RuntimeSecurityError(
                    f"Démarrage réel bloqué : agent '{record.agent_slug}' non exécutable."
                )
        self._transition_record(record, "STARTING")
        self._transition_record(record, "RUNNING")
        now = datetime.now(UTC)
        record.status = "running"
        record.started_at = now
        record.last_heartbeat_at = now
        if pid is not None:
            record.process_pid = pid
            if self.supervisor.get(record.id):
                self.supervisor.attach_pid(record.id, pid=pid)

        await persist_event(
            self.session,
            event_type="runtime.session_started",
            aggregate_type="runtime_session",
            aggregate_id=str(record.id),
            organization_id=record.organization_id,
            payload={
                "session_id": str(record.id),
                "agent_slug": record.agent_slug,
                "is_simulated": record.is_simulated,
                "lifecycle_state": record.lifecycle_state,
            },
        )
        await self.session.flush()
        return record

    async def monitor_agent(
        self,
        session_id: uuid.UUID,
        *,
        now: datetime | None = None,
        organization_id: uuid.UUID | None = None,
        actor: User | None = None,
    ) -> dict[str, Any]:
        """Check supervisor health, resource limits, and synchronize terminal state if violated."""
        record = await self._load_session(
            session_id, organization_id=organization_id, actor=actor
        )
        sup = self.supervisor.get(session_id)
        if sup is None:
            return {
                "session_id": str(session_id),
                "status": record.lifecycle_state,
                "violations": [],
            }
        health = self.supervisor.check_health(session_id, now=now)
        if sup.status != record.lifecycle_state:
            record.lifecycle_state = sup.status
            record.termination_reason = sup.termination_reason
            record.resource_usage = health["usage"]
            if sup.status in TERMINAL_RUNTIME_STATES:
                record.status = "failed" if sup.status in {"FAILED", "TIMED_OUT"} else "interrupted"
                record.completed_at = now or datetime.now(UTC)
                record.error_code = sup.termination_reason
            await self.session.flush()
        return health

    async def pause_agent(
        self,
        session_id: uuid.UUID,
        *,
        reason: str = "paused_by_ceo",
        organization_id: uuid.UUID | None = None,
        actor: User | None = None,
    ) -> RuntimeSession:
        record = await self._load_session(
            session_id, organization_id=organization_id, actor=actor
        )
        if self.supervisor.get(session_id):
            self.supervisor.pause(session_id, reason=reason)
        self._transition_record(record, "PAUSED", reason=reason)
        await self.session.flush()
        return record

    async def resume_agent(
        self,
        session_id: uuid.UUID,
        *,
        reason: str = "resumed_by_ceo",
        organization_id: uuid.UUID | None = None,
        actor: User | None = None,
    ) -> RuntimeSession:
        record = await self._load_session(
            session_id, organization_id=organization_id, actor=actor
        )
        if self.supervisor.get(session_id):
            self.supervisor.resume(session_id, reason=reason)
        self._transition_record(record, "RUNNING", reason=reason)
        record.last_heartbeat_at = datetime.now(UTC)
        await self.session.flush()
        return record

    async def terminate_agent(
        self,
        session_id: uuid.UUID,
        *,
        reason: str = "terminated_by_ceo",
        force: bool = False,
        cancelled: bool = False,
        organization_id: uuid.UUID | None = None,
        actor: User | None = None,
    ) -> RuntimeSession:
        target = "CANCELLED" if cancelled else "TERMINATED"
        record = await self._load_session(
            session_id, organization_id=organization_id, actor=actor
        )
        if self.supervisor.get(session_id):
            self.supervisor.stop(session_id, force=force, reason=reason, target_state=target)
        if record.lifecycle_state not in TERMINAL_RUNTIME_STATES:
            self._transition_record(record, target, reason=reason)
        record.status = "interrupted"
        record.completed_at = datetime.now(UTC)
        await persist_event(
            self.session,
            event_type="runtime.session_interrupted",
            aggregate_type="runtime_session",
            aggregate_id=str(record.id),
            organization_id=record.organization_id,
            payload={
                "session_id": str(record.id),
                "lifecycle_state": record.lifecycle_state,
                "reason": reason,
            },
        )
        await self.session.flush()
        return record

    async def cleanup_session(
        self,
        session_id: uuid.UUID,
        *,
        remove_workspace: bool = False,
        organization_id: uuid.UUID | None = None,
        actor: User | None = None,
    ) -> bool:
        """Release supervisor tracking and optionally clean up isolated session workspace."""
        record = await self._load_session(
            session_id, organization_id=organization_id, actor=actor
        )
        if record.lifecycle_state not in TERMINAL_RUNTIME_STATES:
            raise RuntimeSecurityError(
                "Impossible de nettoyer une session non terminale."
            )
        self.supervisor.remove(session_id)
        if remove_workspace:
            ws_path = validate_workspace_path(
                Path(record.workspace_path), self.workspaces.workspaces_root
            )
            if ws_path.exists():
                shutil.rmtree(ws_path, ignore_errors=True)
        return True

    def _transition_record(
        self,
        record: RuntimeSession,
        target_state: str,
        *,
        reason: str | None = None,
    ) -> None:
        new_state = validate_runtime_transition(record.lifecycle_state, target_state)
        record.lifecycle_state = new_state
        if reason:
            record.termination_reason = reason
        sup: SupervisedProcessRecord | None = self.supervisor.get(record.id)
        if sup is not None and sup.status != new_state:
            sup.status = new_state

    async def _load_session(
        self,
        session_id: uuid.UUID,
        *,
        organization_id: uuid.UUID | None = None,
        actor: User | None = None,
    ) -> RuntimeSession:
        record = (
            await self.session.execute(
                select(RuntimeSession).where(RuntimeSession.id == session_id)
            )
        ).scalar_one_or_none()
        if record is None:
            raise RuntimeSecurityError(f"Session runtime introuvable: {session_id}")
        if organization_id is not None and record.organization_id != organization_id:
            raise RuntimeSecurityError("Accès runtime refusé : organisation non autorisée.")
        if actor is not None:
            await assert_org_access(self.session, actor, record.organization_id)
        return record
