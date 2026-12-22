from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx, redact_sensitive
from app.database.models.agent import Agent
from app.database.models.mission import Mission, MissionLog
from app.database.models.runtime_session import RuntimeSession
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.phase5.access import accessible_organization_ids, assert_org_access
from app.modules.runtime.port import AgentRuntimePort
from app.modules.runtime.sandbox_profile import probe_host_sandbox_capabilities
from app.modules.runtime.security import RuntimeSecurityError
from app.modules.runtime.workspace import MissionWorkspace, MissionWorkspaceManager
from app.repositories.audit_repository import AuditRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.runtime_repository import RuntimeRepository
from app.schemas.events import EventEnvelope
from app.schemas.runtime import (
    RuntimeEvent,
    RuntimeExecutionResult,
    RuntimeInstructionRequest,
    RuntimeSessionSummary,
    RuntimeStatusResponse,
)


class RuntimeService:
    """Governed orchestration bridge between NEXORA backend, AgentRuntimePort, DB, and SSE."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        runtime: AgentRuntimePort | None = None,
        workspace_manager: MissionWorkspaceManager | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.runtime = runtime
        self.workspaces = workspace_manager or MissionWorkspaceManager(
            settings.resolved_workspaces_root
        )
        self.repo = RuntimeRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.audit = AuditRepository(session)

    def get_read_only_status(self) -> RuntimeStatusResponse:
        """Return runtime availability and governance settings without invoking the LLM."""
        binary = Path(self.settings.ANTIGRAVITY_BINARY_PATH)
        caps = probe_host_sandbox_capabilities(
            docker_image=self.settings.RUNTIME_DOCKER_IMAGE,
            seccomp_profile_path=self.settings.resolved_seccomp_profile_path,
        )
        return RuntimeStatusResponse(
            configured_binary_path=str(binary),
            binary_present=binary.exists() and binary.is_file() and not binary.is_symlink(),
            runtime_enabled=self.settings.ANTIGRAVITY_RUNTIME_ENABLED,
            required_tool_permission=self.settings.RUNTIME_REQUIRED_TOOL_PERMISSION,
            max_concurrent_sessions=self.settings.RUNTIME_MAX_CONCURRENT_SESSIONS,
            default_timeout_seconds=self.settings.RUNTIME_DEFAULT_TIMEOUT_SECONDS,
            workspaces_root=Path(self.workspaces.workspaces_root).name,
            sandbox_mode=self.settings.RUNTIME_SANDBOX_MODE,
            docker_image=self.settings.RUNTIME_DOCKER_IMAGE,
            sandbox_network_mode=self.settings.RUNTIME_SANDBOX_NETWORK_MODE,
            docker_available=bool(caps["docker_available"]),
            sandbox_image_present=bool(caps["sandbox_image_present"]),
            seccomp_profile_present=bool(caps["seccomp_profile_present"]),
            cgroup_v2_available=bool(caps["cgroup_v2_available"]),
            lot_1_agents=[
                "awa",
                "moussa",
                "software-analyst",
                "software-developer",
                "qa-engineer",
            ],
        )

    async def list_sessions(
        self,
        *,
        actor: User | None = None,
        organization_id: uuid.UUID | None = None,
        mission_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> list[RuntimeSessionSummary]:
        org_id: uuid.UUID | None = organization_id
        if actor is not None:
            if org_id is not None:
                await assert_org_access(self.session, actor, org_id)
            else:
                allowed = await accessible_organization_ids(self.session, actor)
                if allowed is not None:
                    if not allowed:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail="Aucune organisation accessible pour cet utilisateur.",
                        )
                    org_id = next(iter(allowed))
        if org_id is None:
            org = await self.org_repo.get_organization_by_slug("nexora")
            if org is None:
                return []
            org_id = org.id
        rows = await self.repo.list_recent(
            organization_id=org_id,
            mission_id=mission_id,
            limit=limit,
        )
        return [RuntimeSessionSummary.model_validate(row) for row in rows]

    async def prepare_workspace_for_mission(
        self,
        *,
        mission_id: uuid.UUID,
        actor: User | None = None,
    ) -> MissionWorkspace:
        """Build an isolated workspace directory from an existing PostgreSQL mission."""
        mission = (
            await self.session.execute(select(Mission).where(Mission.id == mission_id))
        ).scalar_one_or_none()
        if mission is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission introuvable."
            )
        if actor is not None:
            await assert_org_access(self.session, actor, mission.organization_id)
        agent = (
            await self.session.execute(
                select(Agent).where(
                    Agent.id == mission.assigned_agent_id,
                    Agent.organization_id == mission.organization_id,
                )
            )
        ).scalar_one_or_none()
        if agent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Agent assigné introuvable."
            )

        instructions = (
            f"# Agent {agent.display_name} ({agent.slug})\n\n"
            f"Rôle : {agent.role_title}\n"
            f"Mission de l'agent : {agent.mission}\n"
            f"Exclusions impératives : {', '.join(agent.exclusions or [])}\n"
        )
        context: dict[str, Any] = {
            "title": mission.title,
            "objective": mission.objective,
            "priority": mission.priority,
            "status": mission.status,
            "expected_result": mission.expected_result,
            "expected_deliverables": list(mission.expected_deliverables or []),
            "acceptance_criteria": list(mission.acceptance_criteria or []),
        }
        return self.workspaces.prepare_workspace(
            mission_id=mission.id,
            agent_slug=agent.slug,
            agent_instructions=instructions,
            mission_context=context,
            approved_skill_names=[],
        )

    async def execute_session(
        self,
        *,
        request: RuntimeInstructionRequest,
        actor: User,
    ) -> RuntimeExecutionResult:
        """Execute a governed runtime session, persist state, and emit normalized SSE events."""
        if self.runtime is None:
            raise RuntimeSecurityError("No AgentRuntimePort instance configured.")

        allowed = await accessible_organization_ids(self.session, actor)
        if allowed is not None:
            if not allowed:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Aucune organisation accessible pour cet utilisateur.",
                )
            org_id = next(iter(allowed))
        else:
            org = await self.org_repo.get_organization_by_slug("nexora")
            if org is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
                )
            org_id = org.id
        await assert_org_access(self.session, actor, org_id)

        identity = self.runtime.identify()
        agent = (
            await self.session.execute(
                select(Agent).where(
                    Agent.organization_id == org_id,
                    Agent.slug == request.agent_slug,
                )
            )
        ).scalar_one_or_none()
        if agent is None or not agent.is_enabled:
            raise RuntimeSecurityError(
                f"Agent '{request.agent_slug}' is disabled or missing and cannot use a runtime."
            )
        if not identity.is_simulated:
            if not self.settings.ANTIGRAVITY_RUNTIME_ENABLED:
                raise RuntimeSecurityError(
                    "ANTIGRAVITY_RUNTIME_ENABLED=false : exécution réelle verrouillée."
                )
            if not agent.is_executable:
                raise RuntimeSecurityError(
                    f"Agent '{agent.slug}' a is_executable=False : exécution réelle interdite."
                )

        if request.mission_id is not None:
            mission = (
                await self.session.execute(
                    select(Mission).where(
                        Mission.id == request.mission_id,
                        Mission.organization_id == org_id,
                    )
                )
            ).scalar_one_or_none()
            if mission is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Mission introuvable dans l'organisation.",
                )

        record = RuntimeSession(
            id=request.session_id,
            organization_id=org_id,
            mission_id=request.mission_id,
            conversation_id=request.conversation_id,
            started_by_user_id=actor.id,
            runtime_name=identity.runtime_name,
            adapter_kind=identity.adapter_kind,
            is_simulated=identity.is_simulated,
            binary_path=identity.binary_path,
            agent_slug=request.agent_slug,
            workspace_path=str(request.workspace_path.resolve()),
            status="pending",
            sandbox_enabled=request.sandbox_enabled,
            tool_permission_mode=request.tool_permission,
            started_at=datetime.now(UTC),
        )
        await self.repo.create(record)

        envelopes: list[EventEnvelope] = []
        handle = await self.runtime.start_session(request)
        record.status = "running"

        async for evt in self.runtime.stream_events(handle):
            env = await self._persist_runtime_event(
                evt=evt,
                actor_id=str(actor.id),
                mission_id=request.mission_id,
            )
            envelopes.append(env)

        result = await self.runtime.get_result(handle.session_id)
        record.external_session_id = result.external_session_id
        record.status = result.status
        record.observed_permission_mode = result.observed_permission_mode
        record.usage_stats = result.usage.model_dump()
        record.result_summary = result.response_text
        record.error_code = result.error_code
        record.error_message = result.error_message
        record.completed_at = datetime.now(UTC)

        if request.mission_id is not None:
            self.session.add(
                MissionLog(
                    mission_id=request.mission_id,
                    entry_type="runtime_trace",
                    actor_user_id=actor.id,
                    message=(
                        f"Session runtime ({identity.adapter_kind}, "
                        f"simulated={identity.is_simulated}) terminée : {result.status}"
                    ),
                    details=redact_sensitive(
                        {
                            "runtime_session_id": str(result.session_id),
                            "external_session_id": result.external_session_id,
                            "status": result.status,
                            "is_simulated": result.is_simulated,
                            "usage": result.usage.model_dump(),
                            "error_code": result.error_code,
                        }
                    ),
                )
            )

        await self.audit.record(
            action="runtime.session_finished",
            target_type="runtime_session",
            target_id=str(record.id),
            actor_user_id=actor.id,
            status="success" if result.status == "completed" else "failure",
            correlation_id=correlation_id_ctx.get(),
            details={
                "adapter_kind": identity.adapter_kind,
                "is_simulated": identity.is_simulated,
                "runtime_status": result.status,
                "sandbox_enforced": result.sandbox_enforced,
                "observed_permission_mode": result.observed_permission_mode,
                "error_code": result.error_code,
            },
        )
        await self.session.commit()

        for env in envelopes:
            await publish_event_to_redis(env, self.settings)

        return result

    async def _persist_runtime_event(
        self,
        *,
        evt: RuntimeEvent,
        actor_id: str,
        mission_id: uuid.UUID | None,
    ) -> EventEnvelope:
        payload = redact_sensitive(
            {
                "session_id": str(evt.session_id),
                "external_session_id": evt.external_session_id,
                "mission_id": str(mission_id) if mission_id else None,
                "is_simulated": evt.is_simulated,
                "sequence": evt.sequence,
                "step_type": evt.step_type,
                "text_delta": evt.text_delta,
                "tool_name": evt.tool_name,
                "tool_call_id": evt.tool_call_id,
                "permission_resource": evt.permission_resource,
                "permission_request_id": evt.permission_request_id,
                "observed_permission_mode": evt.observed_permission_mode,
                "error_code": evt.error_code,
                "error_message": evt.error_message,
                "usage": evt.usage.model_dump() if evt.usage else None,
            }
        )
        return await persist_event(
            self.session,
            event_type=evt.event_type,
            aggregate_type="runtime_session",
            aggregate_id=str(evt.session_id),
            actor_id=actor_id,
            payload=payload,
        )
