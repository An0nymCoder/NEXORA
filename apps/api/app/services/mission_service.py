from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.agent import Agent
from app.database.models.conversation import Conversation
from app.database.models.department import Department
from app.database.models.mission import Mission, MissionDependency, MissionLog
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.orchestration.delegation_policy import validate_delegation_target
from app.modules.orchestration.dependencies import (
    get_unmet_dependencies,
    validate_parent_hierarchy,
    would_create_cycle,
)
from app.modules.orchestration.state_machine import (
    ALL_MISSION_STATUSES,
    validate_mission_transition,
)
from app.repositories.audit_repository import AuditRepository
from app.repositories.mission_repository import MissionRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.events import EventEnvelope
from app.schemas.missions import (
    MissionCreateRequest,
    MissionDelegateRequest,
    MissionDependencyAddRequest,
    MissionDetailResponse,
    MissionListResponse,
    MissionLogCreateRequest,
    MissionLogItem,
    MissionSummary,
    MissionTransitionRequest,
)


class MissionService:
    """Mission lifecycle, delegation, dependency DAG, and progress tracking service."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings
        self.missions = MissionRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.audit = AuditRepository(session)

    async def _require_org_id(self) -> uuid.UUID:
        org = await self.org_repo.get_organization_by_slug("nexora")
        if org is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
            )
        return org.id

    async def _get_org_mission(self, mission_id: uuid.UUID, org_id: uuid.UUID) -> Mission:
        mission = await self.missions.get_by_id(mission_id)
        if mission is None or mission.organization_id != org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission introuvable."
            )
        return mission

    async def _load_org_lookups(
        self, org_id: uuid.UUID
    ) -> tuple[dict[uuid.UUID, Department], dict[uuid.UUID, Agent]]:
        depts = await self.org_repo.list_departments(org_id)
        agents = await self.org_repo.list_agents(org_id)
        return {d.id: d for d in depts}, {a.id: a for a in agents}

    async def serialize_missions(self, rows: list[Mission]) -> list[MissionSummary]:
        if not rows:
            return []
        org_id = rows[0].organization_id
        dept_map, agent_map = await self._load_org_lookups(org_id)
        ids = [r.id for r in rows]
        deps_map = await self.missions.get_dependency_ids_map(ids)
        sub_counts = await self.missions.get_subtask_counts_map(ids)

        result: list[MissionSummary] = []
        for m in rows:
            dept = dept_map[m.department_id]
            ag = agent_map[m.assigned_agent_id]
            delegator = agent_map.get(m.delegated_by_agent_id) if m.delegated_by_agent_id else None
            result.append(
                MissionSummary(
                    id=m.id,
                    conversation_id=m.conversation_id,
                    parent_mission_id=m.parent_mission_id,
                    department_id=dept.id,
                    department_slug=dept.slug,
                    department_name=dept.name,
                    department_color=dept.color_hex,
                    assigned_agent_id=ag.id,
                    assigned_agent_slug=ag.slug,
                    assigned_agent_name=ag.display_name,
                    delegated_by_agent_slug=delegator.slug if delegator else None,
                    title=m.title,
                    description=m.description,
                    objective=m.objective,
                    original_ceo_request=m.original_ceo_request,
                    priority=m.priority,
                    status=m.status,
                    expected_result=m.expected_result,
                    expected_deliverables=list(m.expected_deliverables or []),
                    acceptance_criteria=list(m.acceptance_criteria or []),
                    execution_summary=m.execution_summary,
                    execution_error=m.execution_error,
                    deliverable_refs=list(m.deliverable_refs or []),
                    requires_ceo_approval=m.requires_ceo_approval,
                    approval_notes=m.approval_notes,
                    due_at=m.due_at,
                    started_at=m.started_at,
                    completed_at=m.completed_at,
                    created_at=m.created_at,
                    updated_at=m.updated_at,
                    subtasks_count=sub_counts.get(m.id, 0),
                    depends_on_ids=deps_map.get(m.id, []),
                )
            )
        return result

    async def _resolve_dept_and_agent(
        self,
        *,
        org_id: uuid.UUID,
        department_slug: str,
        assigned_agent_slug: str,
        actor: User,
        ip_address: str | None,
        delegating_agent: Agent | None = None,
    ) -> tuple[Department, Agent]:
        dept = (
            await self.session.execute(
                select(Department).where(
                    Department.organization_id == org_id,
                    Department.slug == department_slug.strip(),
                )
            )
        ).scalar_one_or_none()
        if dept is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Département introuvable : '{department_slug}'.",
            )

        ag = (
            await self.session.execute(
                select(Agent).where(
                    Agent.organization_id == org_id,
                    Agent.slug == assigned_agent_slug.strip(),
                )
            )
        ).scalar_one_or_none()
        if ag is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Agent introuvable : '{assigned_agent_slug}'.",
            )

        ok, reason = validate_delegation_target(
            department=dept,
            target_agent=ag,
            delegating_agent=delegating_agent,
        )
        if not ok:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="mission.delegation.denied",
                target_type="agent",
                target_id=str(ag.id),
                status="denied",
                correlation_id=correlation_id_ctx.get(),
                ip_address=ip_address,
                details={
                    "department_slug": dept.slug,
                    "target_agent_slug": ag.slug,
                    "reason": reason,
                },
            )
            await self.session.commit()
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

        return dept, ag

    async def _publish_all(self, events: list[EventEnvelope]) -> None:
        if not self.settings:
            return
        for ev in events:
            await publish_event_to_redis(ev, self.settings)

    async def list_missions(
        self,
        *,
        status_filter: str | None = None,
        department_slug: str | None = None,
        assigned_agent_slug: str | None = None,
        priority: str | None = None,
        conversation_id: uuid.UUID | None = None,
        parent_mission_id: uuid.UUID | None = None,
        include_subtasks: bool = True,
    ) -> MissionListResponse:
        org = await self.org_repo.get_organization_by_slug("nexora")
        if org is None:
            return MissionListResponse(items=[], total=0, counts_by_status={})

        rows = await self.missions.list_missions(
            org.id,
            status=status_filter,
            department_slug=department_slug,
            assigned_agent_slug=assigned_agent_slug,
            priority=priority,
            conversation_id=conversation_id,
            parent_mission_id=parent_mission_id,
            top_level_only=not include_subtasks and parent_mission_id is None,
        )
        items = await self.serialize_missions(rows)
        raw_counts = await self.missions.count_by_status(org.id)
        counts = {s: raw_counts.get(s, 0) for s in ALL_MISSION_STATUSES}
        return MissionListResponse(items=items, total=len(items), counts_by_status=counts)

    async def get_mission_detail(self, mission_id: uuid.UUID) -> MissionDetailResponse:
        org_id = await self._require_org_id()
        mission = await self._get_org_mission(mission_id, org_id)

        subtasks_rows = await self.missions.list_subtasks(mission.id)
        dep_rows = await self.missions.list_dependencies(mission.id)
        block_rows = await self.missions.list_blocking_dependents(mission.id)
        logs_rows = await self.missions.list_logs(mission.id)

        return MissionDetailResponse(
            mission=(await self.serialize_missions([mission]))[0],
            subtasks=await self.serialize_missions(subtasks_rows),
            dependencies=await self.serialize_missions(dep_rows),
            blocks=await self.serialize_missions(block_rows),
            logs=[MissionLogItem.model_validate(log_item) for log_item in logs_rows],
        )

    async def create_mission(
        self,
        *,
        payload: MissionCreateRequest,
        actor: User,
        ip_address: str | None = None,
        delegating_agent: Agent | None = None,
        source_message_id: uuid.UUID | None = None,
        approved_by_user_id: uuid.UUID | None = None,
        approved_at: datetime | None = None,
        commit: bool = True,
        out_events: list[EventEnvelope] | None = None,
    ) -> MissionSummary:
        org_id = await self._require_org_id()

        dept, ag = await self._resolve_dept_and_agent(
            org_id=org_id,
            department_slug=payload.department_slug,
            assigned_agent_slug=payload.assigned_agent_slug,
            actor=actor,
            ip_address=ip_address,
            delegating_agent=delegating_agent,
        )

        if payload.conversation_id is not None:
            conv = (
                await self.session.execute(
                    select(Conversation).where(
                        Conversation.id == payload.conversation_id,
                        Conversation.organization_id == org_id,
                    )
                )
            ).scalar_one_or_none()
            if conv is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Conversation introuvable.",
                )

        if payload.parent_mission_id is not None:
            parent = await self.missions.get_by_id(payload.parent_mission_id)
            if parent is None or parent.organization_id != org_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Mission parente introuvable.",
                )
            parent_ok, parent_err = await validate_parent_hierarchy(
                self.session,
                parent_mission_id=parent.id,
                organization_id=org_id,
                max_depth=5,
            )
            if not parent_ok:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=parent_err,
                )

        initial_status = "awaiting_approval" if payload.requires_ceo_approval else "planned"
        approval_notes = (payload.approval_reason or "").strip()
        mission = Mission(
            organization_id=org_id,
            conversation_id=payload.conversation_id,
            source_message_id=source_message_id,
            parent_mission_id=payload.parent_mission_id,
            department_id=dept.id,
            assigned_agent_id=ag.id,
            delegated_by_agent_id=delegating_agent.id if delegating_agent else None,
            created_by_user_id=actor.id,
            title=payload.title.strip(),
            description=payload.description.strip(),
            objective=payload.objective.strip(),
            original_ceo_request=payload.original_ceo_request.strip(),
            priority=payload.priority,
            status=initial_status,
            expected_result=payload.expected_result.strip(),
            expected_deliverables=payload.expected_deliverables,
            acceptance_criteria=payload.acceptance_criteria,
            requires_ceo_approval=payload.requires_ceo_approval,
            approval_notes=approval_notes,
            approved_by_user_id=approved_by_user_id,
            approved_at=approved_at,
            due_at=payload.due_at,
        )
        self.session.add(mission)
        await self.session.flush()

        for dep_id in dict.fromkeys(payload.depends_on_mission_ids):
            dep_mission = await self.missions.get_by_id(dep_id)
            if dep_mission is None or dep_mission.organization_id != org_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Mission prérequise introuvable : {dep_id}",
                )
            if await would_create_cycle(
                self.session,
                mission_id=mission.id,
                depends_on_mission_id=dep_id,
                organization_id=org_id,
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Dépendance circulaire détectée.",
                )
            self.session.add(
                MissionDependency(mission_id=mission.id, depends_on_mission_id=dep_id)
            )

        log_details: dict[str, object] = {
            "department_slug": dept.slug,
            "assigned_agent_slug": ag.slug,
        }
        if payload.approval_reason:
            log_details["approval_reason"] = payload.approval_reason.strip()
        if payload.constraints:
            log_details["constraints"] = list(payload.constraints)
        if payload.complexity:
            log_details["complexity"] = payload.complexity
        if payload.estimated_effort:
            log_details["estimated_effort"] = payload.estimated_effort
        if payload.required_competencies:
            log_details["required_competencies"] = list(payload.required_competencies)

        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="assignment",
                from_status=None,
                to_status=initial_status,
                actor_user_id=actor.id,
                actor_agent_id=delegating_agent.id if delegating_agent else None,
                message=f"Mission créée et assignée à {ag.display_name} ({dept.name}).",
                details=log_details,
            )
        )

        corr_id = correlation_id_ctx.get()
        audit_entry = await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="mission.created",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "title": mission.title,
                "department_slug": dept.slug,
                "assigned_agent_slug": ag.slug,
                "status": initial_status,
            },
        )
        ev_created = await persist_event(
            self.session,
            event_type="mission.created",
            aggregate_type="mission",
            aggregate_id=str(mission.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "title": mission.title,
                "status": initial_status,
                "department_slug": dept.slug,
                "assigned_agent_slug": ag.slug,
            },
        )
        ev_audit = await persist_event(
            self.session,
            event_type="audit.created",
            aggregate_type="audit_log",
            aggregate_id=str(audit_entry.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"action": audit_entry.action, "target_type": "mission"},
        )
        if commit:
            await self.session.commit()
            await self.session.refresh(mission)
            await self._publish_all([ev_created, ev_audit])
        else:
            await self.session.flush()
            if out_events is not None:
                out_events.extend([ev_created, ev_audit])
        return (await self.serialize_missions([mission]))[0]

    async def transition_mission(
        self,
        *,
        mission_id: uuid.UUID,
        payload: MissionTransitionRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> MissionDetailResponse:
        org_id = await self._require_org_id()
        mission = await self._get_org_mission(mission_id, org_id)

        corr_id = correlation_id_ctx.get()
        current = mission.status
        target = payload.target_status

        ok, reason = validate_mission_transition(
            current_status=current,
            target_status=target,
            reopen=payload.reopen,
            requires_ceo_approval=mission.requires_ceo_approval,
        )
        if not ok:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="mission.transition.denied",
                target_type="mission",
                target_id=str(mission.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"from": current, "to": target, "reason": reason},
            )
            await self.session.commit()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason)

        # Require explicit CEO confirmation to leave awaiting_approval toward execution
        if current == "awaiting_approval" and target == "queued":
            if actor.role.lower() != "ceo" or not payload.ceo_approved:
                denial_msg = (
                    "Validation CEO explicite requise (`ceo_approved=true`) pour lancer une "
                    "mission en attente d'approbation."
                )
                await self.audit.record(
                    actor_user_id=actor.id,
                    actor_type="user",
                    action="mission.approval.denied",
                    target_type="mission",
                    target_id=str(mission.id),
                    status="denied",
                    correlation_id=corr_id,
                    ip_address=ip_address,
                    details={"from": current, "to": target},
                )
                await self.session.commit()
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=denial_msg)
            mission.approval_notes = payload.note.strip() or f"Approuvé par {actor.email}"
            mission.approved_by_user_id = actor.id
            mission.approved_at = datetime.now(UTC)

        # Enforce prerequisite DAG completion before running
        if target == "running":
            unmet = await get_unmet_dependencies(self.session, mission_id=mission.id)
            if unmet:
                titles = ", ".join(m.title for m in unmet)
                block_msg = (
                    f"Exécution bloquée : les missions prérequises suivantes ne sont pas "
                    f"terminées ({titles})."
                )
                await self.audit.record(
                    actor_user_id=actor.id,
                    actor_type="user",
                    action="mission.transition.denied",
                    target_type="mission",
                    target_id=str(mission.id),
                    status="denied",
                    correlation_id=corr_id,
                    ip_address=ip_address,
                    details={
                        "from": current,
                        "to": target,
                        "unmet_dependencies": [str(m.id) for m in unmet],
                    },
                )
                await self.session.commit()
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=block_msg)

        now = datetime.now(UTC)
        mission.status = target
        if target == "running" and mission.started_at is None:
            mission.started_at = now
        if target == "completed":
            mission.completed_at = now
        elif payload.reopen:
            mission.completed_at = None

        if payload.execution_summary is not None:
            mission.execution_summary = payload.execution_summary.strip()
        if payload.execution_error is not None:
            mission.execution_error = payload.execution_error.strip()
        if payload.deliverable_refs is not None:
            mission.deliverable_refs = [ref.model_dump() for ref in payload.deliverable_refs]

        log_msg = payload.note.strip() or f"Statut mis à jour : {current} -> {target}."
        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="status_change",
                from_status=current,
                to_status=target,
                actor_user_id=actor.id,
                message=log_msg,
                details={"reopen": payload.reopen, "ceo_approved": payload.ceo_approved},
            )
        )

        audit_entry = await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="mission.status_changed",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"from": current, "to": target, "reopen": payload.reopen},
        )
        ev_status = await persist_event(
            self.session,
            event_type="mission.status_changed",
            aggregate_type="mission",
            aggregate_id=str(mission.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"title": mission.title, "from_status": current, "to_status": target},
        )
        ev_audit = await persist_event(
            self.session,
            event_type="audit.created",
            aggregate_type="audit_log",
            aggregate_id=str(audit_entry.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"action": audit_entry.action, "target_type": "mission"},
        )
        await self.session.commit()

        await self._publish_all([ev_status, ev_audit])
        return await self.get_mission_detail(mission.id)

    async def delegate_mission(
        self,
        *,
        mission_id: uuid.UUID,
        payload: MissionDelegateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> MissionDetailResponse:
        org_id = await self._require_org_id()
        mission = await self._get_org_mission(mission_id, org_id)

        awa = (
            await self.session.execute(
                select(Agent).where(
                    Agent.organization_id == mission.organization_id,
                    Agent.slug == "awa",
                )
            )
        ).scalar_one_or_none()
        if awa is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Agent délégant Awa introuvable : délégation bloquée (fail-closed).",
            )

        dept, ag = await self._resolve_dept_and_agent(
            org_id=mission.organization_id,
            department_slug=payload.department_slug,
            assigned_agent_slug=payload.assigned_agent_slug,
            actor=actor,
            ip_address=ip_address,
            delegating_agent=awa,
        )

        mission.department_id = dept.id
        mission.assigned_agent_id = ag.id
        mission.delegated_by_agent_id = awa.id
        if payload.due_at is not None:
            mission.due_at = payload.due_at
        if payload.expected_result is not None:
            mission.expected_result = payload.expected_result.strip()

        corr_id = correlation_id_ctx.get()
        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="assignment",
                from_status=mission.status,
                to_status=mission.status,
                actor_user_id=actor.id,
                actor_agent_id=awa.id,
                message=payload.note.strip()
                or f"Mission déléguée à {ag.display_name} ({dept.name}).",
                details={"department_slug": dept.slug, "assigned_agent_slug": ag.slug},
            )
        )
        audit_entry = await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="mission.delegated",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"department_slug": dept.slug, "assigned_agent_slug": ag.slug},
        )
        ev_del = await persist_event(
            self.session,
            event_type="mission.delegated",
            aggregate_type="mission",
            aggregate_id=str(mission.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "title": mission.title,
                "department_slug": dept.slug,
                "assigned_agent_slug": ag.slug,
            },
        )
        ev_audit = await persist_event(
            self.session,
            event_type="audit.created",
            aggregate_type="audit_log",
            aggregate_id=str(audit_entry.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"action": audit_entry.action, "target_type": "mission"},
        )
        await self.session.commit()

        await self._publish_all([ev_del, ev_audit])
        return await self.get_mission_detail(mission.id)

    async def add_mission_log(
        self,
        *,
        mission_id: uuid.UUID,
        payload: MissionLogCreateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> MissionDetailResponse:
        org_id = await self._require_org_id()
        mission = await self._get_org_mission(mission_id, org_id)

        if payload.deliverable_ref is not None:
            refs = list(mission.deliverable_refs or [])
            refs.append(payload.deliverable_ref.model_dump())
            mission.deliverable_refs = refs

        if payload.entry_type == "report":
            mission.execution_summary = payload.message.strip()
        elif payload.entry_type == "error":
            mission.execution_error = payload.message.strip()

        corr_id = correlation_id_ctx.get()
        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type=payload.entry_type,
                from_status=mission.status,
                to_status=mission.status,
                actor_user_id=actor.id,
                message=payload.message.strip(),
                details=(
                    {"deliverable_ref": payload.deliverable_ref.model_dump()}
                    if payload.deliverable_ref
                    else {}
                ),
            )
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action=f"mission.log.{payload.entry_type}",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"entry_type": payload.entry_type},
        )
        ev_upd = await persist_event(
            self.session,
            event_type="mission.updated",
            aggregate_type="mission",
            aggregate_id=str(mission.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"title": mission.title, "entry_type": payload.entry_type},
        )
        await self.session.commit()

        await self._publish_all([ev_upd])
        return await self.get_mission_detail(mission.id)

    async def add_dependency(
        self,
        *,
        mission_id: uuid.UUID,
        payload: MissionDependencyAddRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> MissionDetailResponse:
        org_id = await self._require_org_id()
        # Serialize concurrent DAG mutations per organization to prevent race-created cycles.
        lock_key = int.from_bytes(
            hashlib.blake2b(org_id.bytes, digest_size=8).digest(),
            "big",
            signed=True,
        )
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key}
        )

        mission = await self.missions.get_by_id(mission_id)
        prereq = await self.missions.get_by_id(payload.depends_on_mission_id)
        if (
            mission is None
            or prereq is None
            or mission.organization_id != org_id
            or prereq.organization_id != org_id
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Mission ou dépendance introuvable.",
            )

        corr_id = correlation_id_ctx.get()
        if await would_create_cycle(
            self.session,
            mission_id=mission.id,
            depends_on_mission_id=prereq.id,
            organization_id=org_id,
        ):
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="mission.dependency.denied",
                target_type="mission",
                target_id=str(mission.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={
                    "depends_on_mission_id": str(prereq.id),
                    "reason": "circular_dependency_detected",
                },
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Dépendance circulaire interdite entre missions.",
            )

        existing = (
            await self.session.execute(
                select(MissionDependency).where(
                    MissionDependency.mission_id == mission.id,
                    MissionDependency.depends_on_mission_id == prereq.id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            self.session.add(
                MissionDependency(mission_id=mission.id, depends_on_mission_id=prereq.id)
            )
            self.session.add(
                MissionLog(
                    mission_id=mission.id,
                    entry_type="comment",
                    from_status=mission.status,
                    to_status=mission.status,
                    actor_user_id=actor.id,
                    message=f"Dépendance ajoutée : attend la clôture de '{prereq.title}'.",
                    details={"depends_on_mission_id": str(prereq.id)},
                )
            )
            ev_upd = await persist_event(
                self.session,
                event_type="mission.updated",
                aggregate_type="mission",
                aggregate_id=str(mission.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={"title": mission.title, "depends_on": str(prereq.id)},
            )
            await self.session.commit()
            await self._publish_all([ev_upd])

        return await self.get_mission_detail(mission.id)
