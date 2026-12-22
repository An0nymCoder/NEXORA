from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.agent import Agent
from app.database.models.collaboration import (
    AgentActivityEvent,
    GovernanceRequest,
    Orchestration,
    OrchestrationTask,
    TaskAssignment,
)
from app.database.models.department import Department
from app.database.models.mission import Mission, MissionLog
from app.database.models.skill import MissionSkillSelection, Skill
from app.database.models.user import User
from app.database.session import get_session_factory
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.orchestration.delegation_policy import validate_delegation_target
from app.modules.phase5.access import (
    accessible_organization_ids_subquery,
    assert_org_access,
    is_ceo_user,
)
from app.modules.phase5.constants import ASSIGNMENT_STATUSES, UNAVAILABLE_AGENT_STATUSES
from app.repositories.audit_repository import AuditRepository
from app.schemas.events import EventEnvelope
from app.schemas.phase5 import (
    AssignmentCancelRequest,
    AssignmentCreateRequest,
    AssignmentListResponse,
    AssignmentReassignRequest,
    TaskAssignmentItem,
)

logger = logging.getLogger(__name__)


class DelegationService:
    """Transactional, audited delegation engine limited to Phase 1 enabled leads."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditRepository(session)

    async def _publish(self, events: list[EventEnvelope]) -> None:
        if not self.settings:
            return
        for ev in events:
            await publish_event_to_redis(ev, self.settings)

    async def _serialize_assignments(
        self, rows: list[TaskAssignment]
    ) -> list[TaskAssignmentItem]:
        if not rows:
            return []
        mission_ids = list({r.mission_id for r in rows})
        agent_ids = list({r.agent_id for r in rows})
        dept_ids = list({r.department_id for r in rows})
        missions = {
            m.id: m
            for m in (
                await self.session.execute(select(Mission).where(Mission.id.in_(mission_ids)))
            ).scalars().all()
        }
        agents = {
            a.id: a
            for a in (
                await self.session.execute(select(Agent).where(Agent.id.in_(agent_ids)))
            ).scalars().all()
        }
        depts = {
            d.id: d
            for d in (
                await self.session.execute(
                    select(Department).where(Department.id.in_(dept_ids))
                )
            ).scalars().all()
        }
        items: list[TaskAssignmentItem] = []
        for row in rows:
            mission = missions.get(row.mission_id)
            agent = agents.get(row.agent_id)
            dept = depts.get(row.department_id)
            items.append(
                TaskAssignmentItem(
                    id=row.id,
                    organization_id=row.organization_id,
                    mission_id=row.mission_id,
                    mission_title=mission.title if mission else "",
                    orchestration_task_id=row.orchestration_task_id,
                    agent_id=row.agent_id,
                    agent_slug=agent.slug if agent else "",
                    agent_name=agent.display_name if agent else "",
                    department_id=row.department_id,
                    department_slug=dept.slug if dept else "",
                    status=row.status,
                    reason=row.reason,
                    assigned_by_user_id=row.assigned_by_user_id,
                    assigned_by_agent_id=row.assigned_by_agent_id,
                    idempotency_key=row.idempotency_key,
                    created_at=row.created_at,
                    ended_at=row.ended_at,
                )
            )
        return items

    async def _serialize_one(self, row: TaskAssignment) -> TaskAssignmentItem:
        return (await self._serialize_assignments([row]))[0]

    async def _get_mission(
        self, mission_id: uuid.UUID, *, for_update: bool = False
    ) -> Mission:
        stmt = select(Mission).where(Mission.id == mission_id)
        if for_update:
            stmt = stmt.with_for_update()
        mission = (await self.session.execute(stmt)).scalar_one_or_none()
        if mission is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission introuvable."
            )
        return mission

    async def _resolve_agent(self, org_id: uuid.UUID, slug: str) -> Agent:
        agent = (
            await self.session.execute(
                select(Agent).where(
                    Agent.organization_id == org_id, Agent.slug == slug.strip()
                )
            )
        ).scalar_one_or_none()
        if agent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Agent introuvable : '{slug}'.",
            )
        return agent

    async def _validate_skills_approved(self, mission_id: uuid.UUID) -> None:
        rows = (
            await self.session.execute(
                select(MissionSkillSelection, Skill)
                .join(Skill, Skill.id == MissionSkillSelection.skill_id)
                .where(MissionSkillSelection.mission_id == mission_id)
            )
        ).all()
        for selection, skill in rows:
            if not selection.is_active:
                continue
            if skill.status != "APPROVED" or skill.source_modified_detected:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Attribution refusée : le skill '{skill.slug}' n'est plus APPROVED "
                        "ou a été modifié."
                    ),
                )

    async def _record_denied_audit_isolated(
        self,
        *,
        action: str,
        target_type: str,
        target_id: str,
        actor_user_id: uuid.UUID | None = None,
        correlation_id: str | None = None,
        ip_address: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Persist a denial audit entry in a dedicated transaction.

        Prevents premature commits of unrelated pending changes in the caller session
        and guarantees the HTTP 403 denial stays fail-closed if audit storage fails.
        """
        try:
            factory = get_session_factory()
            async with factory() as audit_session:
                repo = AuditRepository(audit_session)
                await repo.record(
                    actor_user_id=actor_user_id,
                    actor_type="user",
                    action=action,
                    target_type=target_type,
                    target_id=target_id,
                    status="denied",
                    correlation_id=correlation_id or correlation_id_ctx.get(),
                    ip_address=ip_address,
                    details=details,
                )
                await audit_session.commit()
        except Exception:
            logger.exception(
                "Failed to persist isolated denial audit entry",
                extra={"extra_data": {"action": action, "target_id": target_id}},
            )

    async def _validate_target(
        self,
        *,
        mission: Mission,
        agent: Agent,
        department: Department,
        actor_user_id: uuid.UUID | None = None,
        correlation_id: str | None = None,
        ip_address: str | None = None,
    ) -> None:
        if agent.organization_id != mission.organization_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Attribution refusée : agent hors organisation.",
            )
        ok, reason = validate_delegation_target(
            department=department, target_agent=agent, delegating_agent=None
        )
        if not ok:
            await self._record_denied_audit_isolated(
                action="delegation.target.denied",
                target_type="agent",
                target_id=str(agent.id),
                actor_user_id=actor_user_id,
                correlation_id=correlation_id,
                ip_address=ip_address,
                details={"reason": reason, "mission_id": str(mission.id)},
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)
        if agent.status.lower() in UNAVAILABLE_AGENT_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Attribution refusée : l'agent '{agent.slug}' est indisponible "
                    f"(statut déclaré '{agent.status}')."
                ),
            )
        if not agent.responsibilities:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Attribution refusée : compétences/responsabilités non déclarées.",
            )
        await self._validate_skills_approved(mission.id)

    async def _active_assignment(self, mission_id: uuid.UUID) -> TaskAssignment | None:
        return (
            await self.session.execute(
                select(TaskAssignment).where(
                    TaskAssignment.mission_id == mission_id,
                    TaskAssignment.status == "ACTIVE",
                )
            )
        ).scalar_one_or_none()

    async def _lookup_idempotency(
        self, org_id: uuid.UUID, idempotency_key: str | None
    ) -> TaskAssignment | None:
        if not idempotency_key:
            return None
        return (
            await self.session.execute(
                select(TaskAssignment).where(
                    TaskAssignment.organization_id == org_id,
                    TaskAssignment.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()

    async def assign(
        self,
        *,
        payload: AssignmentCreateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> TaskAssignmentItem:
        mission = await self._get_mission(payload.mission_id, for_update=True)
        await assert_org_access(self.session, actor, mission.organization_id)
        existing_by_key = await self._lookup_idempotency(
            mission.organization_id, payload.idempotency_key
        )
        if existing_by_key is not None:
            return await self._serialize_one(existing_by_key)

        active = await self._active_assignment(mission.id)
        if active is not None and active.agent_id:
            current_agent = (
                await self.session.execute(select(Agent).where(Agent.id == active.agent_id))
            ).scalar_one_or_none()
            if current_agent is not None and current_agent.slug == payload.agent_slug.strip():
                current_dept = (
                    await self.session.execute(
                        select(Department).where(Department.id == current_agent.department_id)
                    )
                ).scalar_one()
                await self._validate_target(
                    mission=mission,
                    agent=current_agent,
                    department=current_dept,
                    actor_user_id=actor.id,
                    correlation_id=correlation_id_ctx.get(),
                    ip_address=ip_address,
                )
                return await self._serialize_one(active)
            return await self._reassign_internal(
                mission=mission,
                active=active,
                target_slug=payload.agent_slug,
                reason=payload.reason,
                ceo_approved=payload.ceo_approved,
                idempotency_key=payload.idempotency_key,
                actor=actor,
                ip_address=ip_address,
            )
        return await self._assign_internal(
            mission=mission,
            active=None,
            target_slug=payload.agent_slug,
            reason=payload.reason,
            ceo_approved=payload.ceo_approved,
            idempotency_key=payload.idempotency_key,
            actor=actor,
            ip_address=ip_address,
            event_type="task.assigned",
        )

    async def reassign(
        self,
        *,
        mission_id: uuid.UUID,
        payload: AssignmentReassignRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> TaskAssignmentItem:
        mission = await self._get_mission(mission_id, for_update=True)
        await assert_org_access(self.session, actor, mission.organization_id)
        existing_by_key = await self._lookup_idempotency(
            mission.organization_id, payload.idempotency_key
        )
        if existing_by_key is not None:
            return await self._serialize_one(existing_by_key)
        active = await self._active_assignment(mission.id)
        if active is None:
            return await self._assign_internal(
                mission=mission,
                active=None,
                target_slug=payload.agent_slug,
                reason=payload.reason,
                ceo_approved=payload.ceo_approved,
                idempotency_key=payload.idempotency_key,
                actor=actor,
                ip_address=ip_address,
                event_type="task.assigned",
            )
        return await self._reassign_internal(
            mission=mission,
            active=active,
            target_slug=payload.agent_slug,
            reason=payload.reason,
            ceo_approved=payload.ceo_approved,
            idempotency_key=payload.idempotency_key,
            actor=actor,
            ip_address=ip_address,
        )

    async def _assign_internal(
        self,
        *,
        mission: Mission,
        active: TaskAssignment | None,
        target_slug: str,
        reason: str,
        ceo_approved: bool,
        idempotency_key: str | None,
        actor: User,
        ip_address: str | None,
        event_type: str,
        governance_record: GovernanceRequest | None = None,
    ) -> TaskAssignmentItem:
        corr_id = correlation_id_ctx.get()
        agent = await self._resolve_agent(mission.organization_id, target_slug)
        department = (
            await self.session.execute(
                select(Department).where(Department.id == agent.department_id)
            )
        ).scalar_one()
        await self._validate_target(
            mission=mission,
            agent=agent,
            department=department,
            actor_user_id=actor.id,
            correlation_id=corr_id,
            ip_address=ip_address,
        )

        if mission.department_id != department.id:
            if not ceo_approved:
                await self._record_reassignment_denied(
                    mission=mission,
                    actor=actor,
                    corr_id=corr_id,
                    ip_address=ip_address,
                    reason="changement_departement_validation_ceo_requise",
                    target_slug=target_slug,
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "Réattribution inter-département refusée : validation CEO explicite "
                        "requise (ceo_approved=true)."
                    ),
                )
            if not is_ceo_user(actor):
                await self._record_reassignment_denied(
                    mission=mission,
                    actor=actor,
                    corr_id=corr_id,
                    ip_address=ip_address,
                    reason="acteur_non_ceo_pour_validation_sensible",
                    target_slug=target_slug,
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "Validation sensible refusée : seul le CEO peut approuver un "
                        "changement de département."
                    ),
                )
            mission.department_id = department.id

        previous_agent_id = mission.assigned_agent_id
        now = datetime.now(UTC)
        if active is not None:
            active.status = "REASSIGNED"
            active.ended_at = now
            await self.session.flush()

        orchestration_task = (
            await self.session.execute(
                select(OrchestrationTask).where(OrchestrationTask.mission_id == mission.id)
            )
        ).scalar_one_or_none()
        assignment = TaskAssignment(
            organization_id=mission.organization_id,
            mission_id=mission.id,
            orchestration_task_id=orchestration_task.id if orchestration_task else None,
            agent_id=agent.id,
            department_id=department.id,
            assigned_by_user_id=actor.id,
            status="ACTIVE",
            reason=reason.strip(),
            idempotency_key=idempotency_key,
        )
        self.session.add(assignment)
        await self.session.flush()

        mission.assigned_agent_id = agent.id
        if orchestration_task is not None:
            orchestration_task.assigned_agent_id = agent.id

        is_reassignment = previous_agent_id != agent.id or active is not None
        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="assignment",
                from_status=mission.status,
                to_status=mission.status,
                actor_user_id=actor.id,
                message=reason.strip()
                or f"Mission attribuée à {agent.display_name} ({department.name}).",
                details={
                    "agent_slug": agent.slug,
                    "department_slug": department.slug,
                    "reassignment": is_reassignment,
                },
            )
        )

        events: list[EventEnvelope] = []
        effective_event = "task.reassigned" if is_reassignment else event_type
        events.append(
            await persist_event(
                self.session,
                event_type=effective_event,
                aggregate_type="task_assignment",
                aggregate_id=str(assignment.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={
                    "mission_id": str(mission.id),
                    "agent_slug": agent.slug,
                    "department_slug": department.slug,
                    "reassignment": is_reassignment,
                },
            )
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="delegation.reassigned" if is_reassignment else "delegation.assigned",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "agent_slug": agent.slug,
                "previous_agent_id": str(previous_agent_id) if previous_agent_id else None,
                "department_slug": department.slug,
            },
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=mission.organization_id,
                agent_id=agent.id,
                mission_id=mission.id,
                event_type=effective_event,
                summary=f"Mission '{mission.title}' attribuée à {agent.display_name}.",
                details={"reason": reason.strip()},
                actor_user_id=actor.id,
            )
        )
        if governance_record is not None:
            self.session.add(governance_record)
        await self._recompute_if_orchestrated(mission, actor, ip_address, skip_commit=True)
        await self.session.commit()
        await self.session.refresh(assignment)
        await self._publish(events)
        return await self._serialize_one(assignment)

    async def _reassign_internal(
        self,
        *,
        mission: Mission,
        active: TaskAssignment,
        target_slug: str,
        reason: str,
        ceo_approved: bool,
        idempotency_key: str | None,
        actor: User,
        ip_address: str | None,
    ) -> TaskAssignmentItem:
        corr_id = correlation_id_ctx.get()
        target = await self._resolve_agent(mission.organization_id, target_slug)
        if target.id == active.agent_id:
            return await self._serialize_one(active)
        sensitive = target.department_id != active.department_id
        if sensitive and not ceo_approved:
            await self._record_reassignment_denied(
                mission=mission,
                actor=actor,
                corr_id=corr_id,
                ip_address=ip_address,
                reason="reaffectation_sensible_validation_ceo_requise",
                target_slug=target_slug,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Réattribution sensible refusée : validation CEO explicite requise "
                    "(ceo_approved=true)."
                ),
            )

        governance_record = None
        if sensitive and ceo_approved and is_ceo_user(actor):
            governance_record = GovernanceRequest(
                organization_id=mission.organization_id,
                mission_id=mission.id,
                request_type="REASSIGNMENT",
                status="APPROVED",
                requested_by_user_id=actor.id,
                decided_by_user_id=actor.id,
                payload={
                    "target_agent_slug": target_slug,
                    "previous_agent_id": str(active.agent_id),
                },
                reason=reason.strip(),
                decision_reason=reason.strip(),
                decided_at=datetime.now(UTC),
            )
        return await self._assign_internal(
            mission=mission,
            active=active,
            target_slug=target_slug,
            reason=reason,
            ceo_approved=ceo_approved,
            idempotency_key=idempotency_key,
            actor=actor,
            ip_address=ip_address,
            event_type="task.reassigned",
            governance_record=governance_record,
        )

    async def _record_reassignment_denied(
        self,
        *,
        mission: Mission,
        actor: User,
        corr_id: str | None,
        ip_address: str | None,
        reason: str,
        target_slug: str,
    ) -> None:
        await self._record_denied_audit_isolated(
            action="delegation.reassignment.denied",
            target_type="mission",
            target_id=str(mission.id),
            actor_user_id=actor.id,
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"reason": reason, "target_agent_slug": target_slug},
        )

    async def _recompute_if_orchestrated(
        self,
        mission: Mission,
        actor: User,
        ip_address: str | None,
        *,
        skip_commit: bool,
    ) -> None:
        orchestration = (
            await self.session.execute(
                select(Orchestration)
                .where(Orchestration.mission_id == mission.id)
                .with_for_update()
            )
        ).scalars().first()
        if orchestration is None:
            # Also recompute orchestration that contains this mission as a task.
            task = (
                await self.session.execute(
                    select(OrchestrationTask)
                    .where(OrchestrationTask.mission_id == mission.id)
                    .limit(1)
                )
            ).scalars().first()
            if task is not None:
                orchestration = (
                    await self.session.execute(
                        select(Orchestration)
                        .where(Orchestration.id == task.orchestration_id)
                        .with_for_update()
                    )
                ).scalar_one_or_none()
        if orchestration is None:
            return
        from app.services.orchestration_service import OrchestrationService

        svc = OrchestrationService(self.session, self.settings)
        # Inline recompute without commit so the caller controls the transaction.
        tasks = await svc._load_tasks(orchestration.id)  # noqa: SLF001
        evaluations = await svc._evaluate_nodes(  # noqa: SLF001
            orchestration=orchestration, tasks=tasks
        )
        await svc._apply_evaluations(  # noqa: SLF001
            orchestration=orchestration,
            tasks=tasks,
            evaluations=evaluations,
            actor=actor,
            correlation_id=correlation_id_ctx.get(),
            trigger="delegation_updated",
            persist_events=True,
        )
        if not skip_commit:
            await self.session.commit()

    async def cancel_assignment(
        self,
        *,
        assignment_id: uuid.UUID,
        payload: AssignmentCancelRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> TaskAssignmentItem:
        assignment = (
            await self.session.execute(
                select(TaskAssignment)
                .where(TaskAssignment.id == assignment_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if assignment is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Attribution introuvable."
            )
        await assert_org_access(self.session, actor, assignment.organization_id)
        if assignment.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Attribution déjà clôturée (statut '{assignment.status}').",
            )
        corr_id = correlation_id_ctx.get()
        assignment.status = "CANCELLED"
        assignment.ended_at = datetime.now(UTC)
        mission = await self._get_mission(assignment.mission_id)
        if assignment.orchestration_task_id is not None:
            orch_task = (
                await self.session.execute(
                    select(OrchestrationTask).where(
                        OrchestrationTask.id == assignment.orchestration_task_id
                    )
                )
            ).scalar_one_or_none()
            if orch_task is not None and orch_task.assigned_agent_id == assignment.agent_id:
                orch_task.assigned_agent_id = None
        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="assignment",
                from_status=mission.status,
                to_status=mission.status,
                actor_user_id=actor.id,
                message=payload.reason.strip(),
                details={"assignment_cancelled": str(assignment.id)},
            )
        )
        event = await persist_event(
            self.session,
            event_type="orchestration.updated",
            aggregate_type="task_assignment",
            aggregate_id=str(assignment.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"mission_id": str(mission.id), "assignment_status": "CANCELLED"},
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="delegation.cancelled",
            target_type="task_assignment",
            target_id=str(assignment.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"mission_id": str(mission.id), "reason": payload.reason.strip()},
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=assignment.organization_id,
                agent_id=assignment.agent_id,
                mission_id=mission.id,
                event_type="task.assignment_cancelled",
                summary=f"Attribution annulée pour '{mission.title}'.",
                details={"reason": payload.reason.strip()},
                actor_user_id=actor.id,
            )
        )
        # Recompute orchestration status (assignment removed => PENDING_ASSIGNMENT).
        orchestration = (
            await self.session.execute(
                select(Orchestration).where(Orchestration.mission_id == mission.id)
            )
        ).scalar_one_or_none()
        if orchestration is None:
            task = (
                await self.session.execute(
                    select(OrchestrationTask)
                    .where(OrchestrationTask.mission_id == mission.id)
                    .limit(1)
                )
            ).scalars().first()
            if task is not None:
                orchestration = (
                    await self.session.execute(
                        select(Orchestration).where(Orchestration.id == task.orchestration_id)
                    )
                ).scalar_one_or_none()
        if orchestration is not None:
            await self.session.flush()
            await self._recompute_if_orchestrated(mission, actor, ip_address, skip_commit=True)
        await self.session.commit()
        await self.session.refresh(assignment)
        await self._publish([event])
        return await self._serialize_one(assignment)

    async def list_assignments(
        self,
        *,
        actor: User,
        mission_id: uuid.UUID | None = None,
        agent_id: uuid.UUID | None = None,
        status_filter: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> AssignmentListResponse:
        org_ids = accessible_organization_ids_subquery(actor)
        stmt = select(TaskAssignment)
        count_stmt = select(func.count()).select_from(TaskAssignment)
        filters = []
        if org_ids is not None:
            filters.append(TaskAssignment.organization_id.in_(org_ids))
        if mission_id:
            filters.append(TaskAssignment.mission_id == mission_id)
        if agent_id:
            filters.append(TaskAssignment.agent_id == agent_id)
        if status_filter:
            if status_filter not in ASSIGNMENT_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Statut d'attribution invalide.",
                )
            filters.append(TaskAssignment.status == status_filter)
        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one())
        offset = (page - 1) * page_size
        rows = (
            await self.session.execute(
                stmt.order_by(TaskAssignment.created_at.desc()).offset(offset).limit(page_size)
            )
        ).scalars().all()
        items = await self._serialize_assignments(list(rows))
        return AssignmentListResponse(items=items, total=total, page=page, page_size=page_size)

    async def history(
        self, *, mission_id: uuid.UUID, actor: User
    ) -> AssignmentListResponse:
        mission = await self._get_mission(mission_id)
        await assert_org_access(self.session, actor, mission.organization_id)
        rows = (
            await self.session.execute(
                select(TaskAssignment)
                .where(TaskAssignment.mission_id == mission_id)
                .order_by(TaskAssignment.created_at.asc())
            )
        ).scalars().all()
        items = await self._serialize_assignments(list(rows))
        return AssignmentListResponse(
            items=items, total=len(items), page=1, page_size=max(1, len(items))
        )
