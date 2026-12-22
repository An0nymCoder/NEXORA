from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.agent import Agent
from app.database.models.department import Department
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.phase5.access import accessible_organization_ids, assert_org_access
from app.repositories.audit_repository import AuditRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.organization import (
    AgentSummary,
    AgentUpdateRequest,
    DepartmentDetailResponse,
    DepartmentSummary,
    DepartmentUpdateRequest,
    OrganizationOverviewResponse,
    OrganizationSummary,
    OrganizationUpdateRequest,
)


def _to_department_summary(
    dept: Department,
    *,
    lead: Agent | None,
    active_count: int,
    planned_count: int,
) -> DepartmentSummary:
    return DepartmentSummary(
        id=dept.id,
        slug=dept.slug,
        name=dept.name,
        mission=dept.mission,
        color_hex=dept.color_hex,
        is_operational=dept.is_operational,
        lead_slug=lead.slug if lead else None,
        lead_name=lead.display_name if lead else None,
        active_agents_count=active_count,
        planned_agents_count=planned_count,
    )


def _to_agent_summary(ag: Agent, dept: Department) -> AgentSummary:
    return AgentSummary(
        id=ag.id,
        slug=ag.slug,
        display_name=ag.display_name,
        role_title=ag.role_title,
        department_id=dept.id,
        department_slug=dept.slug,
        department_name=dept.name,
        department_color=dept.color_hex,
        department_is_operational=dept.is_operational,
        mission=ag.mission,
        responsibilities=list(ag.responsibilities or []),
        exclusions=list(ag.exclusions or []),
        governance_rules=dict(ag.governance_rules or {}),
        ai_routing=dict(ag.ai_routing or {}),
        phase=ag.phase,
        is_lead=ag.is_lead,
        is_enabled=ag.is_enabled,
        is_executable=ag.is_executable,
        status=ag.status,
        reports_to_slug=ag.reports_to_slug,
        created_at=ag.created_at,
        updated_at=ag.updated_at,
    )


class OrganizationService:
    """Organization, departments, and agents query and governed administration service."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings
        self.repo = OrganizationRepository(session)
        self.audit = AuditRepository(session)

    async def _resolve_org(self, actor: User | None = None):
        if actor is not None:
            allowed = await accessible_organization_ids(self.session, actor)
            if allowed is not None:
                if not allowed:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Aucune organisation accessible pour cet utilisateur.",
                    )
                return await self.repo.get_organization_by_id(next(iter(allowed)))
        return await self.repo.get_organization_by_slug("nexora")

    async def get_overview(
        self, *, actor: User | None = None
    ) -> OrganizationOverviewResponse:
        org = await self._resolve_org(actor)
        if org is None:
            return OrganizationOverviewResponse(
                organization=None,
                departments=[],
                phase_1_leads=[],
                phase_2_specialists=[],
                phase_2_specialists_count=0,
                phase_2_enabled_count=0,
                active_missions_count=None,
                pending_approvals_count=None,
            )

        departments = await self.repo.list_departments(org.id)
        agents = await self.repo.list_agents(org.id)

        dept_map = {d.id: d for d in departments}
        active_by_dept: dict[uuid.UUID, int] = {d.id: 0 for d in departments}
        planned_by_dept: dict[uuid.UUID, int] = {d.id: 0 for d in departments}
        lead_by_dept: dict[uuid.UUID, Agent] = {}

        phase_1_leads: list[AgentSummary] = []
        phase_2_specialists: list[AgentSummary] = []
        phase_2_enabled = 0

        for ag in agents:
            dept = dept_map[ag.department_id]
            if ag.is_enabled:
                active_by_dept[ag.department_id] = active_by_dept.get(ag.department_id, 0) + 1
            else:
                planned_by_dept[ag.department_id] = planned_by_dept.get(ag.department_id, 0) + 1

            summary = _to_agent_summary(ag, dept)
            if ag.phase == 1 and ag.is_lead:
                lead_by_dept[ag.department_id] = ag
                phase_1_leads.append(summary)
            elif ag.phase == 2:
                phase_2_specialists.append(summary)
                if ag.is_enabled:
                    phase_2_enabled += 1

        dept_summaries = [
            _to_department_summary(
                d,
                lead=lead_by_dept.get(d.id),
                active_count=active_by_dept.get(d.id, 0),
                planned_count=planned_by_dept.get(d.id, 0),
            )
            for d in departments
        ]

        return OrganizationOverviewResponse(
            organization=OrganizationSummary.model_validate(org),
            departments=dept_summaries,
            phase_1_leads=phase_1_leads,
            phase_2_specialists=phase_2_specialists,
            phase_2_specialists_count=len(phase_2_specialists),
            phase_2_enabled_count=phase_2_enabled,
            active_missions_count=None,
            pending_approvals_count=None,
        )

    async def update_organization(
        self,
        *,
        payload: OrganizationUpdateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> OrganizationSummary:
        org = await self._resolve_org(actor)
        if org is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
            )
        await assert_org_access(self.session, actor, org.id)

        changes: dict[str, dict[str, str]] = {}
        if payload.name is not None and payload.name.strip() != org.name:
            changes["name"] = {"from": org.name, "to": payload.name.strip()}
            org.name = payload.name.strip()
        if payload.vision is not None and payload.vision.strip() != org.vision:
            changes["vision"] = {"from": org.vision, "to": payload.vision.strip()}
            org.vision = payload.vision.strip()

        if not changes:
            return OrganizationSummary.model_validate(org)

        corr_id = correlation_id_ctx.get()
        audit_entry = await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="organization.updated",
            target_type="organization",
            target_id=str(org.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"slug": org.slug, "changes": changes},
        )
        org_event = await persist_event(
            self.session,
            event_type="organization.updated",
            aggregate_type="organization",
            aggregate_id=str(org.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"slug": org.slug, "name": org.name, "changes": list(changes.keys())},
        )
        audit_event = await persist_event(
            self.session,
            event_type="audit.created",
            aggregate_type="audit_log",
            aggregate_id=str(audit_entry.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"action": audit_entry.action, "target_type": audit_entry.target_type},
        )
        await self.session.commit()
        await self.session.refresh(org)

        if self.settings:
            await publish_event_to_redis(org_event, self.settings)
            await publish_event_to_redis(audit_event, self.settings)

        return OrganizationSummary.model_validate(org)

    async def list_departments(self, *, actor: User | None = None) -> list[DepartmentSummary]:
        overview = await self.get_overview(actor=actor)
        return overview.departments

    async def get_department_detail(
        self,
        department_id: uuid.UUID,
        *,
        actor: User | None = None,
    ) -> DepartmentDetailResponse:
        dept = await self.repo.get_department_by_id(department_id)
        if dept is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Department not found."
            )
        if actor is not None:
            await assert_org_access(self.session, actor, dept.organization_id)

        agents = await self.repo.list_agents(dept.organization_id, department_slug=dept.slug)
        lead_model: Agent | None = None
        active_count = 0
        planned_count = 0
        agent_summaries: list[AgentSummary] = []

        for ag in agents:
            if ag.is_enabled:
                active_count += 1
            else:
                planned_count += 1
            if ag.is_lead and ag.phase == 1:
                lead_model = ag
            agent_summaries.append(_to_agent_summary(ag, dept))

        return DepartmentDetailResponse(
            department=_to_department_summary(
                dept,
                lead=lead_model,
                active_count=active_count,
                planned_count=planned_count,
            ),
            lead=_to_agent_summary(lead_model, dept) if lead_model else None,
            agents=agent_summaries,
        )

    async def update_department(
        self,
        *,
        department_id: uuid.UUID,
        payload: DepartmentUpdateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> DepartmentDetailResponse:
        dept = await self.repo.get_department_by_id(department_id)
        if dept is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Department not found."
            )
        await assert_org_access(self.session, actor, dept.organization_id)

        changes: dict[str, dict[str, str]] = {}
        if payload.name is not None and payload.name.strip() != dept.name:
            changes["name"] = {"from": dept.name, "to": payload.name.strip()}
            dept.name = payload.name.strip()
        if payload.mission is not None and payload.mission.strip() != dept.mission:
            changes["mission"] = {"from": dept.mission, "to": payload.mission.strip()}
            dept.mission = payload.mission.strip()
        if payload.color_hex is not None and payload.color_hex.lower() != dept.color_hex.lower():
            changes["color_hex"] = {"from": dept.color_hex, "to": payload.color_hex.lower()}
            dept.color_hex = payload.color_hex.lower()

        if not changes:
            return await self.get_department_detail(department_id)

        corr_id = correlation_id_ctx.get()
        audit_entry = await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="department.updated",
            target_type="department",
            target_id=str(dept.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"slug": dept.slug, "changes": changes},
        )
        dept_event = await persist_event(
            self.session,
            event_type="department.updated",
            aggregate_type="department",
            aggregate_id=str(dept.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"slug": dept.slug, "name": dept.name, "changes": list(changes.keys())},
        )
        audit_event = await persist_event(
            self.session,
            event_type="audit.created",
            aggregate_type="audit_log",
            aggregate_id=str(audit_entry.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"action": audit_entry.action, "target_type": audit_entry.target_type},
        )
        await self.session.commit()

        if self.settings:
            await publish_event_to_redis(dept_event, self.settings)
            await publish_event_to_redis(audit_event, self.settings)

        return await self.get_department_detail(department_id)

    async def delete_department(
        self,
        *,
        department_id: uuid.UUID,
        actor: User,
        ip_address: str | None = None,
    ) -> None:
        dept = await self.repo.get_department_by_id(department_id)
        if dept is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Department not found."
            )
        await assert_org_access(self.session, actor, dept.organization_id)

        corr_id = correlation_id_ctx.get()
        if not dept.is_operational or dept.slug == "management":
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="department.delete.denied",
                target_type="department",
                target_id=str(dept.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"slug": dept.slug, "reason": "core_management_department_protected"},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Le département de direction transversale ne peut pas être supprimé.",
            )

        agents_count = await self.repo.count_agents_in_department(dept.id)
        if agents_count > 0:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="department.delete.denied",
                target_type="department",
                target_id=str(dept.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={
                    "slug": dept.slug,
                    "attached_agents_count": agents_count,
                    "reason": "department_has_attached_agents",
                },
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Suppression bloquée : {agents_count} agent(s) sont encore rattachés à ce "
                    "département."
                ),
            )

        audit_entry = await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="department.deleted",
            target_type="department",
            target_id=str(dept.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"slug": dept.slug},
        )
        dept_event = await persist_event(
            self.session,
            event_type="department.deleted",
            aggregate_type="department",
            aggregate_id=str(dept.id),
            organization_id=dept.organization_id,
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"slug": dept.slug, "name": dept.name},
        )
        audit_event = await persist_event(
            self.session,
            event_type="audit.created",
            aggregate_type="audit_log",
            aggregate_id=str(audit_entry.id),
            organization_id=dept.organization_id,
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"action": audit_entry.action, "target_type": audit_entry.target_type},
        )
        await self.session.delete(dept)
        await self.session.commit()

        if self.settings:
            await publish_event_to_redis(dept_event, self.settings)
            await publish_event_to_redis(audit_event, self.settings)

    async def list_agents(
        self,
        *,
        actor: User | None = None,
        department_slug: str | None = None,
        phase: int | None = None,
        is_enabled: bool | None = None,
    ) -> list[AgentSummary]:
        org = await self._resolve_org(actor)
        if org is None:
            return []

        departments = await self.repo.list_departments(org.id)
        dept_map = {d.id: d for d in departments}
        agents = await self.repo.list_agents(
            org.id,
            department_slug=department_slug,
            phase=phase,
            is_enabled=is_enabled,
        )
        return [_to_agent_summary(ag, dept_map[ag.department_id]) for ag in agents]

    async def get_agent_detail(
        self,
        agent_id: uuid.UUID,
        *,
        actor: User | None = None,
    ) -> AgentSummary:
        ag = await self.repo.get_agent_by_id(agent_id)
        if ag is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
        if actor is not None:
            await assert_org_access(self.session, actor, ag.organization_id)
        dept = await self.repo.get_department_by_id(ag.department_id)
        if dept is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Agent department not found."
            )
        return _to_agent_summary(ag, dept)

    async def update_agent(
        self,
        *,
        agent_id: uuid.UUID,
        payload: AgentUpdateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> AgentSummary:
        ag = await self.repo.get_agent_by_id(agent_id)
        if ag is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found.")
        await assert_org_access(self.session, actor, ag.organization_id)
        dept = await self.repo.get_department_by_id(ag.department_id)
        assert dept is not None

        corr_id = correlation_id_ctx.get()

        # Enforce governance lock invariants strictly on the server for both Phase 1 & 2.
        violations: list[str] = []
        if payload.is_executable is not None and payload.is_executable != ag.is_executable:
            violations.append("is_executable_locked_by_governance")
        if payload.is_enabled is not None and payload.is_enabled != ag.is_enabled:
            violations.append(f"agent_activation_state_locked_in_phase_{ag.phase}")
        if payload.status is not None and payload.status != ag.status:
            violations.append(f"agent_status_locked_in_phase_{ag.phase}")
        if payload.exclusions is not None:
            violations.append("exclusions_locked_by_governance")
        if payload.governance_rules is not None:
            violations.append("governance_rules_locked_by_governance")

        if violations:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="agent.governance_violation.denied",
                target_type="agent",
                target_id=str(ag.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"slug": ag.slug, "phase": ag.phase, "violations": violations},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Modification interdite par les règles de gouvernance (Phase {ag.phase}) : "
                    + ", ".join(violations)
                ),
            )

        changes: dict[str, dict[str, object]] = {}
        if payload.display_name is not None and payload.display_name.strip() != ag.display_name:
            changes["display_name"] = {
                "from": ag.display_name,
                "to": payload.display_name.strip(),
            }
            ag.display_name = payload.display_name.strip()
        if payload.role_title is not None and payload.role_title.strip() != ag.role_title:
            changes["role_title"] = {"from": ag.role_title, "to": payload.role_title.strip()}
            ag.role_title = payload.role_title.strip()
        if payload.mission is not None and payload.mission.strip() != ag.mission:
            changes["mission"] = {"from": ag.mission, "to": payload.mission.strip()}
            ag.mission = payload.mission.strip()
        if payload.responsibilities is not None and payload.responsibilities != ag.responsibilities:
            changes["responsibilities"] = {
                "from_count": len(ag.responsibilities or []),
                "to_count": len(payload.responsibilities),
            }
            ag.responsibilities = payload.responsibilities

        if not changes:
            return _to_agent_summary(ag, dept)

        audit_entry = await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="agent.updated",
            target_type="agent",
            target_id=str(ag.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"slug": ag.slug, "phase": ag.phase, "changes": changes},
        )
        ag_event = await persist_event(
            self.session,
            event_type="agent.updated",
            aggregate_type="agent",
            aggregate_id=str(ag.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "slug": ag.slug,
                "display_name": ag.display_name,
                "department_slug": dept.slug,
                "changes": list(changes.keys()),
            },
        )
        audit_event = await persist_event(
            self.session,
            event_type="audit.created",
            aggregate_type="audit_log",
            aggregate_id=str(audit_entry.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"action": audit_entry.action, "target_type": audit_entry.target_type},
        )
        await self.session.commit()
        await self.session.refresh(ag)

        if self.settings:
            await publish_event_to_redis(ag_event, self.settings)
            await publish_event_to_redis(audit_event, self.settings)

        return _to_agent_summary(ag, dept)
