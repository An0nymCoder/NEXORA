from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import redact_text
from app.database.models.agent import Agent
from app.database.models.collaboration import (
    AgentActivityEvent,
    AgentMessage,
    CollaborationRequest,
    GovernanceRequest,
    TaskAssignment,
)
from app.database.models.conversation import Conversation, ConversationMessage
from app.database.models.department import Department
from app.database.models.event import EventOutbox, EventRecord
from app.database.models.mission import Mission, MissionDeliverable
from app.database.models.organization import Organization
from app.database.models.plan_draft import AwaPlanDraft
from app.database.models.runtime_session import RuntimeSession
from app.database.models.skill import AgentSkill, Skill
from app.database.models.user import User
from app.modules.events.event_manager import persist_event
from app.modules.phase5.access import (
    accessible_organization_ids,
    assert_org_access,
    get_default_organization,
)
from app.repositories.audit_repository import AuditRepository
from app.schemas.virtual_office import (
    VirtualAgentDetail,
    VirtualAgentMessageItem,
    VirtualAgentRepresentation,
    VirtualAgentThreadResponse,
    VirtualAgentVisualState,
    VirtualDepartmentSummary,
    VirtualMeetingRoom,
    VirtualOfficeActivityResponse,
    VirtualOfficeOverview,
    VirtualOrganizationSummary,
    VirtualPosition3D,
    VirtualSize3D,
    VirtualSpaceConfig,
    VirtualSupervisionSnapshot,
)
from app.services.supervision_service import SupervisionService

# Static architectural layout for the 3-floor NEXORA Virtual Headquarters.
# Decorative/spatial geometry is defined declaratively here without polluting PostgreSQL.
VIRTUAL_HQ_SPACES: list[VirtualSpaceConfig] = [
    # Floor 0: Operations & Collaboration
    VirtualSpaceConfig(
        id="operations-center",
        name="Operations Center",
        floor=0,
        room_type="operations_center",
        position=VirtualPosition3D(x=-7.0, y=0.0, z=-4.0),
        size=VirtualSize3D(w=7.5, h=3.2, d=6.5),
        accent_color="#22d3ee",
        description=(
            "Centre de supervision temps réel : santé, missions, agents, budgets et outbox."
        ),
    ),
    VirtualSpaceConfig(
        id="collaboration-hub",
        name="Collaboration Hub",
        floor=0,
        room_type="collaboration_hub",
        position=VirtualPosition3D(x=1.5, y=0.0, z=-4.0),
        size=VirtualSize3D(w=7.5, h=3.2, d=6.5),
        accent_color="#8b7cf6",
        description="Espace transversal des collaborations inter-agents et livrables partagés.",
    ),
    VirtualSpaceConfig(
        id="salle-strategie",
        name="Salle Stratégie",
        floor=0,
        room_type="meeting_room",
        position=VirtualPosition3D(x=-6.0, y=0.0, z=4.5),
        size=VirtualSize3D(w=4.5, h=3.0, d=4.5),
        accent_color="#f59e0b",
        description="Salle de réunion dédiée au cadrage stratégique et aux revues CEO.",
    ),
    VirtualSpaceConfig(
        id="salle-architecture",
        name="Salle Architecture",
        floor=0,
        room_type="meeting_room",
        position=VirtualPosition3D(x=0.0, y=0.0, z=4.5),
        size=VirtualSize3D(w=4.5, h=3.0, d=4.5),
        accent_color="#38bdf8",
        description="Salle de réunion technique pour l'alignement inter-départements.",
    ),
    VirtualSpaceConfig(
        id="salle-gouvernance",
        name="Salle Gouvernance",
        floor=0,
        room_type="meeting_room",
        position=VirtualPosition3D(x=6.0, y=0.0, z=4.5),
        size=VirtualSize3D(w=4.5, h=3.0, d=4.5),
        accent_color="#10b981",
        description="Salle de validation et d'arbitrage des approbations CEO.",
    ),
    # Floor 1: Executive & 4 Operational Departments
    VirtualSpaceConfig(
        id="ceo-office",
        name="CEO Office",
        floor=1,
        room_type="ceo_office",
        position=VirtualPosition3D(x=-5.0, y=4.0, z=-5.5),
        size=VirtualSize3D(w=6.5, h=3.2, d=5.0),
        accent_color="#f59e0b",
        description="Bureau central du Founder & CEO : pilotage global, décisions et rapports.",
    ),
    VirtualSpaceConfig(
        id="awa-office",
        name="Awa Office",
        floor=1,
        room_type="awa_office",
        department_slug="management",
        lead_slug="awa",
        position=VirtualPosition3D(x=3.5, y=4.0, z=-5.5),
        size=VirtualSize3D(w=6.5, h=3.2, d=5.0),
        accent_color="#22d3ee",
        description=(
            "Espace central d'Awa : coordination, planification, clarifications et approbations."
        ),
    ),
    VirtualSpaceConfig(
        id="dept-development",
        name="Département Développement",
        floor=1,
        room_type="department",
        department_slug="development",
        lead_slug="moussa",
        position=VirtualPosition3D(x=-7.5, y=4.0, z=2.5),
        size=VirtualSize3D(w=5.2, h=3.2, d=6.2),
        accent_color="#8b7cf6",
        description=(
            "Département Développement (Moussa) : architecture, web, mobile, API, QA et livrables."
        ),
    ),
    VirtualSpaceConfig(
        id="dept-audiovisual",
        name="Département Audiovisuel",
        floor=1,
        room_type="department",
        department_slug="audiovisual",
        lead_slug="fatou",
        position=VirtualPosition3D(x=-2.0, y=4.0, z=2.5),
        size=VirtualSize3D(w=5.2, h=3.2, d=6.2),
        accent_color="#ff5fa2",
        description=(
            "Département Audiovisuel (Fatou) : montage vidéo, motion design et identité visuelle."
        ),
    ),
    VirtualSpaceConfig(
        id="dept-social-media",
        name="Département Social Media",
        floor=1,
        room_type="department",
        department_slug="social-media",
        lead_slug="aminata",
        position=VirtualPosition3D(x=3.5, y=4.0, z=2.5),
        size=VirtualSize3D(w=5.2, h=3.2, d=6.2),
        accent_color="#ffb347",
        description=(
            "Département Social Media (Aminata) : stratégie éditoriale, communauté et publications."
        ),
    ),
    VirtualSpaceConfig(
        id="dept-opportunities",
        name="Département Opportunités & Business",
        floor=1,
        room_type="department",
        department_slug="opportunities",
        lead_slug="cheikh",
        position=VirtualPosition3D(x=9.0, y=4.0, z=2.5),
        size=VirtualSize3D(w=5.2, h=3.2, d=6.2),
        accent_color="#3ddc97",
        description=(
            "Département Opportunités & Business (Cheikh) : prospection, qualification et pipeline."
        ),
    ),
    # Floor 2: R&D Laboratory
    VirtualSpaceConfig(
        id="rd-laboratory",
        name="R&D Laboratory",
        floor=2,
        room_type="rd_lab",
        position=VirtualPosition3D(x=0.0, y=8.0, z=0.0),
        size=VirtualSize3D(w=16.0, h=3.2, d=10.0),
        accent_color="#c084fc",
        description="Laboratoire R&D futur : zones préparatoires sans modèles ou projets inventés.",
        sub_spaces=[
            "Intelligence Artificielle",
            "Machine Learning",
            "Modèles spécialisés",
            "Automatisation",
            "Recherche expérimentale",
        ],
    ),
]

_DEPARTMENT_ROOM_MAP: dict[str, str] = {
    "management": "awa-office",
    "development": "dept-development",
    "audiovisual": "dept-audiovisual",
    "social-media": "dept-social-media",
    "opportunities": "dept-opportunities",
}

_ACTIVE_RUNTIME_STATES = frozenset(
    {"CREATED", "VALIDATING", "READY", "STARTING", "RUNNING", "PAUSED"}
)
_ACTIVE_COLLAB_STATUSES = frozenset({"PENDING", "ACCEPTED", "IN_PROGRESS"})
_PENDING_DRAFT_STATUSES = ("PENDING_CEO_APPROVAL", "NEEDS_CLARIFICATION")
_RECENT_RUNTIME_WINDOW = timedelta(minutes=15)


def resolve_visual_state(
    *,
    agent: Agent,
    runtime_state: str | None,
    active_mission_status: str | None,
    has_active_collaboration: bool,
    has_pending_awa_plan: bool,
    has_completed_mission: bool,
    has_failed_mission: bool,
    active_mission_execution_readiness: str | None = None,
) -> tuple[VirtualAgentVisualState, str]:
    """Explicitly map PostgreSQL agent/mission/collaboration/runtime states to visual states.

    Never deduces state from spatial position and never turns OFFLINE/DISABLED into AVAILABLE.
    """
    if not agent.is_enabled:
        return "DISABLED", "Agent désactivé dans le roster (is_enabled=False)."

    if runtime_state == "PAUSED":
        return "PAUSED", "Session runtime en pause."
    if runtime_state == "FAILED" or has_failed_mission:
        return "FAILED", "Échec détecté sur la dernière mission ou session récente."

    backend_status = (agent.status or "").lower()
    if backend_status == "offline":
        return "OFFLINE", "Statut backend 'offline'."

    if has_active_collaboration:
        return "COLLABORATING", "Collaboration inter-agents active."

    if active_mission_status in {"running"} or runtime_state in {"STARTING", "RUNNING"}:
        return "WORKING", "Mission active en cours d'exécution."

    if active_mission_execution_readiness == "awaiting_execution_auth":
        return "WAITING", "Mission en attente d'autorisation d'exécution."

    if active_mission_status in {"awaiting_approval", "review", "blocked"}:
        return "WAITING", f"Mission en attente ({active_mission_status})."

    if has_pending_awa_plan or backend_status == "planning":
        return "PLANNING", "Planification ou analyse Awa en cours."

    if has_completed_mission and active_mission_status is None:
        return "COMPLETED", "Dernière mission terminée."

    return "AVAILABLE", f"Agent actif prêt (statut backend: {agent.status})."


class VirtualOfficeService:
    """Backend aggregation service for the NEXORA Phase 7 Virtual Headquarters."""

    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def _resolve_org(
        self, actor: User, organization_id: uuid.UUID | None = None
    ) -> Organization:
        if organization_id is not None:
            await assert_org_access(self.session, actor, organization_id)
            org = (
                await self.session.execute(
                    select(Organization).where(Organization.id == organization_id)
                )
            ).scalar_one_or_none()
            if org is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Organisation introuvable."
                )
            return org

        allowed = await accessible_organization_ids(self.session, actor)
        if allowed is not None:
            if not allowed:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Aucune organisation accessible pour cet utilisateur.",
                )
            first_org_id = next(iter(allowed))
            org = (
                await self.session.execute(
                    select(Organization).where(Organization.id == first_org_id)
                )
            ).scalar_one_or_none()
            if org is not None:
                return org

        org = await get_default_organization(self.session)
        await assert_org_access(self.session, actor, org.id)
        return org

    async def _build_agents(
        self, org: Organization
    ) -> tuple[
        list[VirtualAgentRepresentation],
        dict[uuid.UUID, Department],
        list[CollaborationRequest],
    ]:
        departments = list(
            (
                await self.session.execute(
                    select(Department)
                    .where(Department.organization_id == org.id)
                    .order_by(Department.name.asc())
                )
            )
            .scalars()
            .all()
        )
        dept_by_id = {d.id: d for d in departments}

        agents = list(
            (
                await self.session.execute(
                    select(Agent)
                    .where(Agent.organization_id == org.id)
                    .order_by(Agent.phase.asc(), Agent.is_lead.desc(), Agent.display_name.asc())
                )
            )
            .scalars()
            .all()
        )

        missions = list(
            (
                await self.session.execute(
                    select(Mission)
                    .where(Mission.organization_id == org.id)
                    .order_by(Mission.updated_at.desc())
                )
            )
            .scalars()
            .all()
        )

        collaborations = list(
            (
                await self.session.execute(
                    select(CollaborationRequest)
                    .where(CollaborationRequest.organization_id == org.id)
                    .order_by(CollaborationRequest.updated_at.desc())
                )
            )
            .scalars()
            .all()
        )

        runtime_sessions = list(
            (
                await self.session.execute(
                    select(RuntimeSession)
                    .where(RuntimeSession.organization_id == org.id)
                    .order_by(RuntimeSession.updated_at.desc())
                )
            )
            .scalars()
            .all()
        )

        assignments = list(
            (
                await self.session.execute(
                    select(TaskAssignment).where(
                        TaskAssignment.organization_id == org.id,
                        TaskAssignment.status == "ACTIVE",
                    )
                )
            )
            .scalars()
            .all()
        )

        pending_drafts_count = int(
            (
                await self.session.execute(
                    select(func.count())
                    .select_from(AwaPlanDraft)
                    .where(
                        AwaPlanDraft.organization_id == org.id,
                        AwaPlanDraft.status.in_(_PENDING_DRAFT_STATUSES),
                    )
                )
            ).scalar_one()
        )

        skills = list(
            (
                await self.session.execute(
                    select(Skill).where(
                        Skill.organization_id == org.id,
                        Skill.status == "APPROVED",
                    )
                )
            )
            .scalars()
            .all()
        )
        skills_by_id = {s.id: s for s in skills}
        agent_skill_rows = (
            await self.session.execute(
                select(AgentSkill).where(
                    AgentSkill.organization_id == org.id,
                    AgentSkill.is_active.is_(True),
                )
            )
        ).scalars().all()
        agent_skills_map: dict[uuid.UUID, list[str]] = {}
        for link in agent_skill_rows:
            linked_skill = skills_by_id.get(link.skill_id)
            if linked_skill is not None:
                agent_skills_map.setdefault(link.agent_id, []).append(linked_skill.slug)

        recent_activities = list(
            (
                await self.session.execute(
                    select(AgentActivityEvent)
                    .where(AgentActivityEvent.organization_id == org.id)
                    .order_by(AgentActivityEvent.created_at.desc())
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )

        now = datetime.now(UTC)
        representations: list[VirtualAgentRepresentation] = []
        for ag in agents:
            dept = dept_by_id.get(ag.department_id)
            dept_slug = dept.slug if dept else "management"
            dept_name = dept.name if dept else "Direction"

            ag_missions = [m for m in missions if m.assigned_agent_id == ag.id]
            active_mission = next(
                (
                    m
                    for m in ag_missions
                    if m.status not in {"completed", "cancelled", "failed"}
                ),
                None,
            )
            latest_mission = ag_missions[0] if ag_missions else None
            has_completed = bool(latest_mission and latest_mission.status == "completed")
            has_failed = bool(latest_mission and latest_mission.status == "failed")

            ag_collabs = [
                c
                for c in collaborations
                if c.requester_agent_id == ag.id or c.target_agent_id == ag.id
            ]
            has_active_collab = any(
                c.status.upper() in _ACTIVE_COLLAB_STATUSES for c in ag_collabs
            )
            pending_collab_count = sum(
                1 for c in ag_collabs if c.status.upper() == "PENDING"
            )

            ag_runtime = next(
                (
                    rs
                    for rs in runtime_sessions
                    if rs.agent_slug == ag.slug
                    and (
                        rs.lifecycle_state in _ACTIVE_RUNTIME_STATES
                        or (
                            rs.updated_at is not None
                            and (
                                rs.updated_at
                                if rs.updated_at.tzinfo is not None
                                else rs.updated_at.replace(tzinfo=UTC)
                            )
                            >= (now - _RECENT_RUNTIME_WINDOW)
                        )
                    )
                ),
                None,
            )
            runtime_state = ag_runtime.lifecycle_state if ag_runtime else None

            ag_assignments = sum(1 for a in assignments if a.agent_id == ag.id)

            visual_state, reason = resolve_visual_state(
                agent=ag,
                runtime_state=runtime_state,
                active_mission_status=active_mission.status if active_mission else None,
                has_active_collaboration=has_active_collab,
                has_pending_awa_plan=(ag.slug == "awa" and pending_drafts_count > 0),
                has_completed_mission=has_completed,
                has_failed_mission=has_failed,
                active_mission_execution_readiness=(
                    active_mission.execution_readiness if active_mission else None
                ),
            )

            room_id = _DEPARTMENT_ROOM_MAP.get(dept_slug, f"dept-{dept_slug}")
            if visual_state == "COLLABORATING":
                room_id = "collaboration-hub"

            if ag.id in agent_skills_map:
                dept_skills = sorted(agent_skills_map[ag.id])[:12]
            else:
                dept_skills = sorted(
                    s.slug
                    for s in skills
                    if dept_slug in (s.compatible_departments or [])
                )[:12]

            # Real tool permissions come strictly from Agent.allowed_tools (not governance_rules).
            permissions = sorted({str(tool) for tool in (ag.allowed_tools or [])})

            ag_history = [
                {
                    "id": str(ev.id),
                    "event_type": ev.event_type,
                    "summary": ev.summary,
                    "created_at": ev.created_at.isoformat(),
                }
                for ev in recent_activities
                if ev.agent_id == ag.id
            ][:8]

            representations.append(
                VirtualAgentRepresentation(
                    id=ag.id,
                    slug=ag.slug,
                    display_name=ag.display_name,
                    role_title=ag.role_title,
                    description=ag.mission or "",
                    department_id=ag.department_id,
                    department_slug=dept_slug,
                    department_name=dept_name,
                    phase=ag.phase,
                    is_lead=ag.is_lead,
                    is_enabled=ag.is_enabled,
                    is_executable=ag.is_executable,
                    backend_status=ag.status,
                    declared_availability=ag.status if ag.is_enabled else "disabled",
                    visual_state=visual_state,
                    state_reason=reason,
                    assigned_room_id=room_id,
                    skills=dept_skills,
                    permissions=permissions,
                    current_mission_id=active_mission.id if active_mission else None,
                    current_mission_title=active_mission.title if active_mission else None,
                    current_mission_status=active_mission.status if active_mission else None,
                    active_assignments=ag_assignments,
                    pending_collaborations=pending_collab_count,
                    recent_history=ag_history,
                )
            )

        return representations, dept_by_id, collaborations

    async def _build_meeting_rooms(
        self,
        org: Organization,
        collaborations: list[CollaborationRequest],
        agents_by_id: dict[uuid.UUID, VirtualAgentRepresentation],
    ) -> list[VirtualMeetingRoom]:
        room_defs = [
            ("salle-strategie", "Salle Stratégie", 0),
            ("salle-architecture", "Salle Architecture", 0),
            ("salle-gouvernance", "Salle Gouvernance", 0),
        ]
        active_collabs = [
            c
            for c in collaborations
            if c.status.upper() in {"PENDING", "ACCEPTED", "IN_PROGRESS"}
        ]
        missions_map: dict[uuid.UUID, Mission] = {}
        mission_ids = {c.mission_id for c in active_collabs if c.mission_id is not None}
        if mission_ids:
            m_rows = (
                await self.session.execute(
                    select(Mission).where(
                        Mission.organization_id == org.id,
                        Mission.id.in_(list(mission_ids)),
                    )
                )
            ).scalars().all()
            missions_map = {m.id: m for m in m_rows}

        rooms: list[VirtualMeetingRoom] = []
        overflow = active_collabs[len(room_defs) :]
        for idx, (room_id, name, floor) in enumerate(room_defs):
            if idx < len(active_collabs):
                collab = active_collabs[idx]
                p_from = agents_by_id.get(collab.requester_agent_id)
                p_to = agents_by_id.get(collab.target_agent_id)
                participants = [
                    p.display_name for p in (p_from, p_to) if p is not None
                ]
                mission = missions_map.get(collab.mission_id) if collab.mission_id else None
                topic = collab.scope[:160]
                if idx == len(room_defs) - 1 and overflow:
                    extra_names: list[str] = []
                    for extra in overflow:
                        ef = agents_by_id.get(extra.requester_agent_id)
                        et = agents_by_id.get(extra.target_agent_id)
                        for p in (ef, et):
                            if (
                                p is not None
                                and p.display_name not in participants
                                and p.display_name not in extra_names
                            ):
                                extra_names.append(p.display_name)
                    participants.extend(extra_names)
                    topic = f"{topic} (+{len(overflow)} autre(s) collaboration(s) active(s))"
                rooms.append(
                    VirtualMeetingRoom(
                        room_id=room_id,
                        name=name,
                        floor=floor,
                        status="occupied",
                        collaboration_id=collab.id,
                        mission_id=collab.mission_id,
                        mission_title=mission.title if mission else None,
                        participants=participants,
                        topic=topic,
                        updated_at=collab.updated_at,
                    )
                )
            else:
                rooms.append(
                    VirtualMeetingRoom(
                        room_id=room_id,
                        name=name,
                        floor=floor,
                        status="available",
                    )
                )
        return rooms

    async def overview(self, *, actor: User) -> VirtualOfficeOverview:
        org = await self._resolve_org(actor)
        agents, dept_by_id, collaborations = await self._build_agents(org)
        agents_by_id = {a.id: a for a in agents}
        meeting_rooms = await self._build_meeting_rooms(org, collaborations, agents_by_id)

        sup_overview = await SupervisionService(
            session=self.session, settings=self.settings
        ).overview(actor=actor)

        missions = list(
            (
                await self.session.execute(
                    select(Mission).where(Mission.organization_id == org.id)
                )
            )
            .scalars()
            .all()
        )
        deliverables = list(
            (
                await self.session.execute(
                    select(MissionDeliverable).where(
                        MissionDeliverable.organization_id == org.id
                    )
                )
            )
            .scalars()
            .all()
        )

        dept_summaries: list[VirtualDepartmentSummary] = []
        for dept in dept_by_id.values():
            dept_agents = [a for a in agents if a.department_id == dept.id]
            lead = next((a for a in dept_agents if a.is_lead), None)
            dept_missions = [m for m in missions if m.department_id == dept.id]
            dept_mission_ids = {m.id for m in dept_missions}
            dept_deliverables = sum(
                1 for d in deliverables if d.mission_id in dept_mission_ids
            )
            dept_summaries.append(
                VirtualDepartmentSummary(
                    id=dept.id,
                    name=dept.name,
                    slug=dept.slug,
                    description=dept.mission,
                    mission=dept.mission,
                    color_hex=dept.color_hex or "#38bdf8",
                    is_operational=dept.is_operational,
                    lead_agent_id=lead.id if lead else None,
                    lead_slug=lead.slug if lead else None,
                    lead_name=lead.display_name if lead else None,
                    room_id=_DEPARTMENT_ROOM_MAP.get(dept.slug, f"dept-{dept.slug}"),
                    agents_total=len(dept_agents),
                    agents_enabled=sum(1 for a in dept_agents if a.is_enabled),
                    agents_disabled=sum(1 for a in dept_agents if not a.is_enabled),
                    missions_total=len(dept_missions),
                    missions_active=sum(
                        1
                        for m in dept_missions
                        if m.status not in {"completed", "cancelled", "failed"}
                    ),
                    deliverables_count=dept_deliverables,
                )
            )

        counts_by_visual: dict[str, int] = {}
        for a in agents:
            counts_by_visual[a.visual_state] = counts_by_visual.get(a.visual_state, 0) + 1

        awa_drafts_pending = int(
            (
                await self.session.execute(
                    select(func.count())
                    .select_from(AwaPlanDraft)
                    .where(
                        AwaPlanDraft.organization_id == org.id,
                        AwaPlanDraft.status.in_(_PENDING_DRAFT_STATUSES),
                    )
                )
            ).scalar_one()
        )
        awa_agent = next((a for a in agents if a.slug == "awa"), None)

        return VirtualOfficeOverview(
            organization=VirtualOrganizationSummary(
                id=org.id,
                name=org.name,
                slug=org.slug,
                vision=org.vision,
            ),
            phase6_execution_locked=not self.settings.ANTIGRAVITY_RUNTIME_ENABLED,
            runtime_enabled=self.settings.ANTIGRAVITY_RUNTIME_ENABLED,
            planning_enabled=self.settings.ANTIGRAVITY_PLANNING_ENABLED,
            skills_script_execution_enabled=self.settings.SKILLS_ALLOW_SCRIPT_EXECUTION,
            spaces=VIRTUAL_HQ_SPACES,
            departments=dept_summaries,
            agents=agents,
            meeting_rooms=meeting_rooms,
            supervision=VirtualSupervisionSnapshot(
                missions_total=sup_overview.missions_total,
                missions_by_status=sup_overview.missions_by_status,
                missions_awaiting_execution_auth=sup_overview.missions_awaiting_execution_auth,
                pending_collaborations=sup_overview.pending_collaborations,
                pending_governance_requests=sup_overview.pending_governance_requests,
                runtime_sessions_active=sup_overview.runtime_sessions_active,
                outbox_pending_count=sup_overview.outbox_pending_count,
                outbox_failed_count=sup_overview.outbox_failed_count,
                budget_spent_usd=sup_overview.budget_spent_usd,
                budget_limit_usd=sup_overview.budget_limit_usd,
                enabled_leads=sup_overview.enabled_leads,
                disabled_specialists=sup_overview.disabled_specialists,
            ),
            counts_by_visual_state=counts_by_visual,
            recent_events=[ev.model_dump(mode="json") for ev in sup_overview.recent_events],
            awa_summary={
                "agent_id": str(awa_agent.id) if awa_agent else None,
                "visual_state": awa_agent.visual_state if awa_agent else "OFFLINE",
                "proposed_drafts_count": awa_drafts_pending,
                "pending_governance_requests": sup_overview.pending_governance_requests,
                "coordinated_missions_count": sup_overview.missions_total,
            },
        )

    async def list_departments(self, *, actor: User) -> list[VirtualDepartmentSummary]:
        return (await self.overview(actor=actor)).departments

    async def list_agents(self, *, actor: User) -> list[VirtualAgentRepresentation]:
        return (await self.overview(actor=actor)).agents

    async def list_rooms(self, *, actor: User) -> list[VirtualMeetingRoom]:
        return (await self.overview(actor=actor)).meeting_rooms

    async def get_agent_detail(
        self, *, actor: User, agent_id: uuid.UUID
    ) -> VirtualAgentDetail:
        org = await self._resolve_org(actor)
        agents, _, collaborations = await self._build_agents(org)
        rep = next((a for a in agents if a.id == agent_id), None)
        if rep is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent introuvable dans cette organisation.",
            )

        current_mission: dict[str, Any] | None = None
        deliverables: list[dict[str, Any]] = []
        if rep.current_mission_id is not None:
            m = (
                await self.session.execute(
                    select(Mission).where(
                        Mission.id == rep.current_mission_id,
                        Mission.organization_id == org.id,
                    )
                )
            ).scalar_one_or_none()
            if m is not None:
                current_mission = {
                    "id": str(m.id),
                    "title": m.title,
                    "objective": m.objective,
                    "status": m.status,
                    "priority": m.priority,
                    "execution_readiness": m.execution_readiness,
                }
                d_rows = (
                    await self.session.execute(
                        select(MissionDeliverable).where(
                            MissionDeliverable.mission_id == m.id,
                            MissionDeliverable.organization_id == org.id,
                        )
                    )
                ).scalars().all()
                deliverables = [
                    {
                        "id": str(d.id),
                        "title": d.title,
                        "deliverable_type": d.deliverable_type,
                        "validation_status": d.validation_status,
                        "created_at": d.created_at.isoformat(),
                    }
                    for d in d_rows
                ]

        msgs = (
            await self.session.execute(
                select(AgentMessage)
                .where(
                    AgentMessage.organization_id == org.id,
                    or_(
                        AgentMessage.sender_agent_id == agent_id,
                        AgentMessage.recipient_agent_id == agent_id,
                    ),
                )
                .order_by(AgentMessage.created_at.desc())
                .limit(10)
            )
        ).scalars().all()
        communications = [
            {
                "id": str(msg.id),
                "message_type": msg.message_type,
                "content": msg.content[:240],
                "is_read": msg.status == "READ",
                "created_at": msg.created_at.isoformat(),
            }
            for msg in msgs
        ]

        ag_collabs = [
            {
                "id": str(c.id),
                "status": c.status,
                "request_message": c.scope[:200],
                "mission_id": str(c.mission_id) if c.mission_id else None,
                "updated_at": c.updated_at.isoformat(),
            }
            for c in collaborations
            if c.requester_agent_id == agent_id or c.target_agent_id == agent_id
        ][:10]

        return VirtualAgentDetail(
            agent=rep,
            current_mission=current_mission,
            deliverables=deliverables,
            communications=communications,
            collaborations=ag_collabs,
            history=rep.recent_history,
        )

    async def activity(self, *, actor: User, limit: int = 30) -> VirtualOfficeActivityResponse:
        org = await self._resolve_org(actor)
        events = (
            await self.session.execute(
                select(EventRecord)
                .where(EventRecord.organization_id == org.id)
                .order_by(EventRecord.sequence_id.desc())
                .limit(limit)
            )
        ).scalars().all()
        collabs = (
            await self.session.execute(
                select(CollaborationRequest)
                .where(CollaborationRequest.organization_id == org.id)
                .order_by(CollaborationRequest.updated_at.desc())
                .limit(limit)
            )
        ).scalars().all()
        deliverables = (
            await self.session.execute(
                select(MissionDeliverable)
                .where(MissionDeliverable.organization_id == org.id)
                .order_by(MissionDeliverable.created_at.desc())
                .limit(limit)
            )
        ).scalars().all()
        outbox_pending = int(
            (
                await self.session.execute(
                    select(func.count())
                    .select_from(EventOutbox)
                    .where(
                        EventOutbox.organization_id == org.id,
                        EventOutbox.status == "pending",
                    )
                )
            ).scalar_one()
        )
        outbox_failed = int(
            (
                await self.session.execute(
                    select(func.count())
                    .select_from(EventOutbox)
                    .where(
                        EventOutbox.organization_id == org.id,
                        EventOutbox.status == "failed",
                    )
                )
            ).scalar_one()
        )

        return VirtualOfficeActivityResponse(
            events=[
                {
                    "id": str(e.id),
                    "sequence_id": e.sequence_id,
                    "type": e.type,
                    "aggregate_type": e.aggregate_type,
                    "aggregate_id": e.aggregate_id,
                    "created_at": e.created_at.isoformat(),
                }
                for e in events
            ],
            collaborations=[
                {
                    "id": str(c.id),
                    "status": c.status,
                    "mission_id": str(c.mission_id) if c.mission_id else None,
                    "request_message": c.scope[:200],
                    "updated_at": c.updated_at.isoformat(),
                }
                for c in collabs
            ],
            deliverables=[
                {
                    "id": str(d.id),
                    "mission_id": str(d.mission_id),
                    "title": d.title,
                    "deliverable_type": d.deliverable_type,
                    "validation_status": d.validation_status,
                    "created_at": d.created_at.isoformat(),
                }
                for d in deliverables
            ],
            outbox_pending_count=outbox_pending,
            outbox_failed_count=outbox_failed,
        )

    async def get_agent_thread(
        self,
        *,
        actor: User,
        agent_id: uuid.UUID,
        organization_id: uuid.UUID | None = None,
    ) -> VirtualAgentThreadResponse:
        org = await self._resolve_org(actor, organization_id)
        agent = (
            await self.session.execute(
                select(Agent).where(Agent.id == agent_id, Agent.organization_id == org.id)
            )
        ).scalar_one_or_none()
        if agent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Agent introuvable."
            )

        conv = (
            await self.session.execute(
                select(Conversation)
                .where(
                    Conversation.organization_id == org.id,
                    Conversation.owner_user_id == actor.id,
                    Conversation.agent_id == agent.id,
                )
                .order_by(Conversation.updated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        messages: list[VirtualAgentMessageItem] = []
        if conv is not None:
            rows = (
                await self.session.execute(
                    select(ConversationMessage)
                    .where(ConversationMessage.conversation_id == conv.id)
                    .order_by(ConversationMessage.created_at.asc())
                    .limit(100)
                )
            ).scalars().all()
            messages = [
                VirtualAgentMessageItem(
                    id=r.id,
                    sender_type=r.sender_type,
                    content=r.content,
                    structured_payload=dict(r.structured_payload or {}),
                    created_at=r.created_at,
                )
                for r in rows
            ]

        ollama_on = bool(self.settings.OLLAMA_PLANNING_ENABLED)
        return VirtualAgentThreadResponse(
            conversation_id=conv.id if conv else None,
            agent_id=agent.id,
            agent_slug=agent.slug,
            agent_name=agent.display_name,
            is_enabled=agent.is_enabled,
            is_executable=agent.is_executable,
            llm_enabled=bool(self.settings.ANTIGRAVITY_PLANNING_ENABLED),
            runtime_enabled=bool(self.settings.ANTIGRAVITY_RUNTIME_ENABLED),
            ollama_enabled=ollama_on,
            ollama_model=self.settings.OLLAMA_DEFAULT_MODEL if ollama_on else None,
            mode=(
                "ollama_discussion"
                if ollama_on
                else ("discussion_locked" if agent.is_enabled else "standby_phase2")
            ),
            messages=messages,
        )

    @staticmethod
    def _validate_ollama_url(raw_url: str) -> str:
        cleaned = raw_url.strip().rstrip("/")
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"OLLAMA_BASE_URL invalide : '{raw_url}'.")
        return cleaned

    @staticmethod
    def _build_agent_system_prompt(
        *,
        agent: Agent,
        department_name: str,
        active_missions: int = 0,
        decisions_total: int = 0,
    ) -> str:
        resps = "; ".join(str(r) for r in (agent.responsibilities or [])[:6])
        excls = "; ".join(str(e) for e in (agent.exclusions or [])[:5])
        lines = [
            f"Tu es {agent.display_name}, {agent.role_title} au sein de NEXORA "
            f"(département : {department_name}).",
            f"Ta mission : {agent.mission or agent.role_title}.",
        ]
        if resps:
            lines.append(f"Tes responsabilités : {resps}.")
        if excls:
            lines.append(f"Ce que tu ne fais PAS : {excls}.")
        if agent.slug == "awa":
            lines.append(
                f"État réel actuel de NEXORA : {active_missions} projet(s) actif(s), "
                f"{decisions_total} décision(s) à valider. "
                "Tu coordonnes 4 chefs de département : Moussa (Development), Fatou (Audiovisuel), "
                "Aminata (Social Media) et Cheikh (Opportunities). "
                "Quand la demande du CEO est vague (ex. 'j'ai besoin d'une application'), "
                "pose 3 à 4 questions courtes et précises pour clarifier le besoin "
                "et indique quel département prendra le relais."
            )
        elif not agent.is_enabled:
            lines.append(
                "Note de statut : tu es actuellement en veille (Phase 2 — pas encore activé "
                "pour exécution), tu peux néanmoins conseiller le CEO en discussion."
            )
        lines.extend(
            [
                "Règles impératives :",
                f"- L'utilisateur est le CEO (PDG). Parle à la 1re personne en tant que "
                f"{agent.display_name} et adresse-toi directement au CEO (ne t'appelle jamais "
                "toi-même par ton prénom).",
                "- Réponds toujours en français naturel, concis, clair et structuré "
                "(3 à 6 lignes utiles, avec des questions numérotées si le besoin est flou).",
                "- Tu es en mode Discussion uniquement : tu ne peux exécuter aucune commande, "
                "ni modifier aucun fichier, ni lancer aucun déploiement.",
                "- Ne prétends jamais avoir effectué une action technique ou créé une mission.",
            ]
        )
        return "\n".join(lines)

    async def _call_ollama_chat(
        self,
        *,
        system_prompt: str,
        history: list[dict[str, str]],
        user_content: str,
    ) -> tuple[str, dict[str, Any]]:
        model = self.settings.OLLAMA_DEFAULT_MODEL
        try:
            base_url = self._validate_ollama_url(self.settings.OLLAMA_BASE_URL)
            messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
            messages.extend(history[-8:])
            messages.append({"role": "user", "content": user_content})
            async with httpx.AsyncClient(timeout=90.0) as client:
                response = await client.post(
                    f"{base_url}/api/chat",
                    json={
                        "model": model,
                        "messages": messages,
                        "stream": False,
                        "options": {"temperature": 0.4, "num_predict": 380},
                    },
                )
            response.raise_for_status()
            payload = response.json()
            msg_obj = payload.get("message") if isinstance(payload, dict) else None
            text = (
                str(msg_obj.get("content") or "").strip()
                if isinstance(msg_obj, dict)
                else ""
            )
            if not text:
                raise ValueError("Réponse vide retournée par Ollama.")
            total_tokens = int(payload.get("prompt_eval_count") or 0) + int(
                payload.get("eval_count") or 0
            )
            return text, {
                "channel": "virtual_office",
                "mode": "ollama_discussion",
                "llm_invoked": True,
                "provider": "ollama",
                "model": model,
                "cost_usd": 0.0,
                "total_tokens": total_tokens,
            }
        except (httpx.HTTPError, ValueError, OSError) as exc:
            err = redact_text(str(exc))[:240]
            fallback = (
                "Votre message est bien enregistré, mais Ollama local est temporairement "
                f"indisponible ({model}). Vérifiez qu'Ollama tourne puis réessayez."
            )
            return fallback, {
                "channel": "virtual_office",
                "mode": "ollama_error",
                "llm_invoked": False,
                "provider": "ollama",
                "model": model,
                "cost_usd": 0.0,
                "error": err,
            }

    async def send_agent_message(
        self,
        *,
        actor: User,
        agent_id: uuid.UUID,
        content: str,
        organization_id: uuid.UUID | None = None,
    ) -> VirtualAgentThreadResponse:
        clean_content = content.strip()
        if not clean_content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Le message ne peut pas être vide.",
            )

        org = await self._resolve_org(actor, organization_id)
        agent = (
            await self.session.execute(
                select(Agent).where(Agent.id == agent_id, Agent.organization_id == org.id)
            )
        ).scalar_one_or_none()
        if agent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Agent introuvable."
            )
        dept = (
            await self.session.execute(
                select(Department).where(Department.id == agent.department_id)
            )
        ).scalar_one_or_none()
        department_name = dept.name if dept is not None else "NEXORA"

        conv = (
            await self.session.execute(
                select(Conversation)
                .where(
                    Conversation.organization_id == org.id,
                    Conversation.owner_user_id == actor.id,
                    Conversation.agent_id == agent.id,
                )
                .order_by(Conversation.updated_at.desc())
                .limit(1)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if conv is None:
            conv = Conversation(
                organization_id=org.id,
                owner_user_id=actor.id,
                agent_id=agent.id,
                title=f"Discussion directe — {agent.display_name}",
                status="active",
                analysis_state="discussion",
                context_summary=agent.role_title,
            )
            self.session.add(conv)
            await self.session.flush()

        existing_count = int(
            (
                await self.session.execute(
                    select(func.count())
                    .select_from(ConversationMessage)
                    .where(ConversationMessage.conversation_id == conv.id)
                )
            ).scalar_one()
        )
        if existing_count >= 200:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Limite de messages atteinte sur ce fil de discussion (200).",
            )

        history_rows = list(
            (
                await self.session.execute(
                    select(ConversationMessage)
                    .where(ConversationMessage.conversation_id == conv.id)
                    .order_by(ConversationMessage.created_at.desc())
                    .limit(8)
                )
            ).scalars().all()
        )
        history_rows.reverse()
        chat_history = [
            {
                "role": "user" if row.sender_type == "ceo" else "assistant",
                "content": row.content,
            }
            for row in history_rows
        ]

        active_missions = 0
        decisions_total = 0
        if agent.slug == "awa":
            active_missions = int(
                (
                    await self.session.execute(
                        select(func.count())
                        .select_from(Mission)
                        .where(
                            Mission.organization_id == org.id,
                            Mission.status.notin_(["completed", "cancelled", "failed"]),
                        )
                    )
                ).scalar_one()
            )
            pending_gov = int(
                (
                    await self.session.execute(
                        select(func.count())
                        .select_from(GovernanceRequest)
                        .where(
                            GovernanceRequest.organization_id == org.id,
                            GovernanceRequest.status == "PENDING",
                        )
                    )
                ).scalar_one()
            )
            pending_drafts = int(
                (
                    await self.session.execute(
                        select(func.count())
                        .select_from(AwaPlanDraft)
                        .where(
                            AwaPlanDraft.organization_id == org.id,
                            AwaPlanDraft.status.in_(_PENDING_DRAFT_STATUSES),
                        )
                    )
                ).scalar_one()
            )
            decisions_total = pending_gov + pending_drafts

        # Commit CEO message first so no DB row lock is held during local Ollama inference.
        conv_id = conv.id
        org_id = org.id
        agent_slug = agent.slug
        agent_is_enabled = agent.is_enabled
        agent_is_executable = agent.is_executable
        system_prompt = self._build_agent_system_prompt(
            agent=agent,
            department_name=department_name,
            active_missions=active_missions,
            decisions_total=decisions_total,
        )
        ceo_msg = ConversationMessage(
            conversation_id=conv_id,
            sender_type="ceo",
            sender_user_id=actor.id,
            content=clean_content,
            structured_payload={"channel": "virtual_office", "llm_invoked": False},
        )
        self.session.add(ceo_msg)
        conv.updated_at = datetime.now(UTC)
        await self.session.commit()

        if self.settings.OLLAMA_PLANNING_ENABLED:
            reply_text, reply_meta = await self._call_ollama_chat(
                system_prompt=system_prompt,
                history=chat_history,
                user_content=clean_content,
            )
        elif agent_slug == "awa":
            reply_text = (
                f"Bien reçu, CEO. Point en direct : {active_missions} projet(s) actif(s), "
                f"{decisions_total} décision(s) à valider.\n"
                "Votre message est enregistré en mode Discussion "
                "(budget IA à 0 — aucun appel LLM ni exécution lancée)."
            )
            reply_meta = {
                "channel": "virtual_office",
                "mode": "recorded_locked",
                "llm_invoked": False,
                "is_enabled": agent_is_enabled,
                "is_executable": agent_is_executable,
            }
        elif agent_is_enabled:
            reply_text = (
                "Bien reçu, CEO. Votre message est enregistré dans mon fil de discussion.\n"
                "Mode Discussion actif uniquement : l'IA et l'exécution autonome sont "
                "verrouillées (aucun fichier modifié, aucune commande lancée)."
            )
            reply_meta = {
                "channel": "virtual_office",
                "mode": "recorded_locked",
                "llm_invoked": False,
                "is_enabled": agent_is_enabled,
                "is_executable": agent_is_executable,
            }
        else:
            reply_text = (
                "Message bien enregistré dans mon fil.\n"
                "Je suis actuellement en veille (Phase 2 — agent non activé). "
                "Votre demande sera conservée jusqu'à mon activation."
            )
            reply_meta = {
                "channel": "virtual_office",
                "mode": "recorded_locked",
                "llm_invoked": False,
                "is_enabled": agent_is_enabled,
                "is_executable": agent_is_executable,
            }

        agent_msg = ConversationMessage(
            conversation_id=conv_id,
            sender_type="agent",
            sender_agent_id=agent_id,
            content=reply_text,
            structured_payload=reply_meta,
        )
        self.session.add(agent_msg)
        fresh_conv = (
            await self.session.execute(
                select(Conversation).where(Conversation.id == conv_id)
            )
        ).scalar_one_or_none()
        if fresh_conv is not None:
            fresh_conv.updated_at = datetime.now(UTC)

        await AuditRepository(self.session).record(
            actor_user_id=actor.id,
            actor_type="user",
            action="virtual_office.agent_message_sent",
            target_type="agent",
            target_id=str(agent_id),
            status="success",
            details={
                "organization_id": str(org_id),
                "conversation_id": str(conv_id),
                "agent_slug": agent_slug,
                "llm_invoked": bool(reply_meta.get("llm_invoked", False)),
                "provider": reply_meta.get("provider"),
                "mode": reply_meta.get("mode"),
            },
        )
        await persist_event(
            self.session,
            event_type="message.sent",
            aggregate_type="conversation",
            aggregate_id=str(conv_id),
            organization_id=org_id,
            actor_id=str(actor.id),
            payload={
                "conversation_id": str(conv_id),
                "agent_id": str(agent_id),
                "agent_slug": agent_slug,
                "llm_invoked": bool(reply_meta.get("llm_invoked", False)),
            },
        )
        await self.session.commit()
        return await self.get_agent_thread(
            actor=actor, agent_id=agent_id, organization_id=org_id
        )
