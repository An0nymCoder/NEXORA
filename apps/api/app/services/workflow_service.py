from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.agent import Agent
from app.database.models.collaboration import (
    AgentActivityEvent,
    Orchestration,
    OrchestrationTask,
    TaskAssignment,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowStep,
    WorkflowTransition,
)
from app.database.models.mission import Mission
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.phase5.access import (
    accessible_organization_ids_subquery,
    assert_org_access,
)
from app.modules.phase5.constants import WORKFLOW_STATUSES
from app.modules.phase5.orchestrator import compute_orchestration_status
from app.modules.phase5.workflow_machine import (
    validate_preparation_transition,
    validate_ready_conditions,
)
from app.repositories.audit_repository import AuditRepository
from app.schemas.events import EventEnvelope
from app.schemas.phase5 import (
    WorkflowDetail,
    WorkflowListResponse,
    WorkflowStepItem,
    WorkflowStepTransitionRequest,
    WorkflowStepTransitionResponse,
    WorkflowSummary,
    WorkflowTransitionItem,
)


class WorkflowService:
    """DAG workflow persistence, transitions, and restart-safe state preparation."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditRepository(session)

    async def _publish(self, events: list[EventEnvelope]) -> None:
        if not self.settings:
            return
        for ev in events:
            await publish_event_to_redis(ev, self.settings)

    async def _instance_for_orchestration(
        self, orchestration_id: uuid.UUID
    ) -> WorkflowInstance | None:
        return (
            await self.session.execute(
                select(WorkflowInstance).where(
                    WorkflowInstance.orchestration_id == orchestration_id
                )
            )
        ).scalar_one_or_none()

    async def _steps_for(self, instance_id: uuid.UUID) -> list[WorkflowStep]:
        return list(
            (
                await self.session.execute(
                    select(WorkflowStep)
                    .where(WorkflowStep.workflow_instance_id == instance_id)
                    .order_by(WorkflowStep.sequence.asc())
                )
            ).scalars().all()
        )

    async def _workflow_status(self, steps: list[WorkflowStep]) -> str:
        statuses = [s.status for s in steps]
        if not statuses:
            return "CREATED"
        if all(s == "CANCELLED" for s in statuses):
            return "CANCELLED"
        if all(s in {"COMPLETED", "CANCELLED"} for s in statuses):
            return "COMPLETED" if all(s == "COMPLETED" for s in statuses) else "CANCELLED"
        if any(
            s in {"BLOCKED", "FAILED", "AWAITING_APPROVAL", "PENDING_ASSIGNMENT"}
            for s in statuses
        ):
            return "BLOCKED"
        if all(s in {"READY", "COMPLETED"} for s in statuses):
            return "READY"
        return "ACTIVE"

    async def sync_from_orchestration(
        self,
        *,
        orchestration: Orchestration,
        tasks: list[OrchestrationTask],
        actor: User | None,
        correlation_id: str | None,
        trigger: str,
        persist_events: bool = True,
    ) -> list[EventEnvelope]:
        """Mirror orchestration task statuses into workflow steps and log transitions."""
        instance = await self._instance_for_orchestration(orchestration.id)
        if instance is None:
            return []
        steps = await self._steps_for(instance.id)
        tasks_by_mission = {t.mission_id: t for t in tasks}
        events: list[EventEnvelope] = []
        for step in steps:
            task = tasks_by_mission.get(step.mission_id)
            if task is None or task.status == step.status:
                continue
            previous = step.status
            step.status = task.status
            transition = WorkflowTransition(
                workflow_instance_id=instance.id,
                workflow_step_id=step.id,
                from_status=previous,
                to_status=task.status,
                trigger=trigger,
                reason=task.blocked_reason or "Recalcul déterministe de la préparation.",
                actor_user_id=actor.id if actor else None,
                details={"mission_id": str(step.mission_id)},
            )
            self.session.add(transition)
            if persist_events:
                event_type = (
                    "workflow.blocked" if task.status == "BLOCKED" else "workflow.transitioned"
                )
                events.append(
                    await persist_event(
                        self.session,
                        event_type=event_type,
                        aggregate_type="workflow_instance",
                        aggregate_id=str(instance.id),
                        actor_id=str(actor.id) if actor else None,
                        correlation_id=correlation_id,
                        payload={
                            "workflow_id": str(instance.id),
                            "step_id": str(step.id),
                            "mission_id": str(step.mission_id),
                            "from_status": previous,
                            "to_status": task.status,
                            "trigger": trigger,
                        },
                    )
                )
                self.session.add(
                    AgentActivityEvent(
                        organization_id=orchestration.organization_id,
                        agent_id=task.assigned_agent_id,
                        mission_id=step.mission_id,
                        orchestration_id=orchestration.id,
                        event_type=f"workflow.step.{task.status.lower()}",
                        summary=f"Étape workflow {previous} -> {task.status}",
                        details={"from": previous, "to": task.status, "trigger": trigger},
                        actor_user_id=actor.id if actor else None,
                    )
                )
        instance.status = await self._workflow_status(steps)
        waves = [s.wave for s in steps if s.status not in {"COMPLETED", "CANCELLED"}]
        instance.current_wave = min(waves) if waves else 0
        return events

    async def _serialize_steps(
        self, steps: list[WorkflowStep]
    ) -> list[WorkflowStepItem]:
        mission_ids = [s.mission_id for s in steps]
        missions = {}
        if mission_ids:
            rows = (
                await self.session.execute(select(Mission).where(Mission.id.in_(mission_ids)))
            ).scalars().all()
            missions = {m.id: m for m in rows}
        active_assignments: dict[uuid.UUID, TaskAssignment] = {}
        if mission_ids:
            a_rows = (
                await self.session.execute(
                    select(TaskAssignment).where(
                        TaskAssignment.mission_id.in_(mission_ids),
                        TaskAssignment.status == "ACTIVE",
                    )
                )
            ).scalars().all()
            active_assignments = {row.mission_id: row for row in a_rows}
        agent_map: dict[uuid.UUID, Agent] = {}
        agent_ids: set[uuid.UUID] = {m.assigned_agent_id for m in missions.values()}
        agent_ids.update(a.agent_id for a in active_assignments.values() if a.agent_id)
        if agent_ids:
            agents = (
                await self.session.execute(select(Agent).where(Agent.id.in_(agent_ids)))
            ).scalars().all()
            agent_map = {a.id: a for a in agents}
        items: list[WorkflowStepItem] = []
        for step in steps:
            mission = missions.get(step.mission_id)
            active = active_assignments.get(step.mission_id)
            agent_id = (
                active.agent_id
                if active
                else (mission.assigned_agent_id if mission else None)
            )
            agent = agent_map.get(agent_id) if agent_id else None
            items.append(
                WorkflowStepItem(
                    id=step.id,
                    workflow_instance_id=step.workflow_instance_id,
                    mission_id=step.mission_id,
                    mission_title=mission.title if mission else "",
                    orchestration_task_id=step.orchestration_task_id,
                    step_key=step.step_key,
                    sequence=step.sequence,
                    wave=step.wave,
                    is_parallel=step.is_parallel,
                    status=step.status,
                    depends_on_step_ids=list(step.depends_on_step_ids or []),
                    assigned_agent_slug=agent.slug if agent else None,
                )
            )
        return items

    async def _serialize_transition(
        self, transition: WorkflowTransition
    ) -> WorkflowTransitionItem:
        return WorkflowTransitionItem(
            id=transition.id,
            workflow_instance_id=transition.workflow_instance_id,
            workflow_step_id=transition.workflow_step_id,
            from_status=transition.from_status,
            to_status=transition.to_status,
            trigger=transition.trigger,
            reason=transition.reason,
            actor_user_id=transition.actor_user_id,
            idempotency_key=transition.idempotency_key,
            details=dict(transition.details or {}),
            created_at=transition.created_at,
        )

    async def _load_transitions(self, instance_id: uuid.UUID) -> list[WorkflowTransition]:
        return list(
            (
                await self.session.execute(
                    select(WorkflowTransition)
                    .where(WorkflowTransition.workflow_instance_id == instance_id)
                    .order_by(WorkflowTransition.created_at.asc())
                )
            ).scalars().all()
        )

    async def _serialize_summary(
        self, instance: WorkflowInstance
    ) -> WorkflowSummary:
        definition = (
            await self.session.execute(
                select(WorkflowDefinition).where(WorkflowDefinition.id == instance.definition_id)
            )
        ).scalar_one()
        mission = (
            await self.session.execute(select(Mission).where(Mission.id == instance.mission_id))
        ).scalar_one()
        steps = await self._steps_for(instance.id)
        return WorkflowSummary(
            id=instance.id,
            organization_id=instance.organization_id,
            definition_id=definition.id,
            mission_id=instance.mission_id,
            mission_title=mission.title,
            orchestration_id=instance.orchestration_id,
            name=definition.name,
            strategy=definition.strategy,
            version=definition.version,
            status=instance.status,
            current_wave=instance.current_wave,
            step_count=len(steps),
            ready_steps=sum(1 for s in steps if s.status == "READY"),
            blocked_steps=sum(1 for s in steps if s.status == "BLOCKED"),
            created_at=instance.created_at,
            updated_at=instance.updated_at,
        )

    async def _serialize_detail(self, instance: WorkflowInstance) -> WorkflowDetail:
        summary = await self._serialize_summary(instance)
        steps = await self._steps_for(instance.id)
        transitions = await self._load_transitions(instance.id)
        return WorkflowDetail(
            **summary.model_dump(),
            steps=await self._serialize_steps(steps),
            transitions=[await self._serialize_transition(t) for t in transitions],
        )

    async def list_workflows(
        self,
        *,
        actor: User,
        status_filter: str | None = None,
        mission_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> WorkflowListResponse:
        org_ids = accessible_organization_ids_subquery(actor)
        stmt = select(WorkflowInstance)
        count_stmt = select(func.count()).select_from(WorkflowInstance)
        filters = []
        if org_ids is not None:
            filters.append(WorkflowInstance.organization_id.in_(org_ids))
        if status_filter:
            if status_filter not in WORKFLOW_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Statut de workflow invalide.",
                )
            filters.append(WorkflowInstance.status == status_filter)
        if mission_id:
            filters.append(WorkflowInstance.mission_id == mission_id)
        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one())
        offset = (page - 1) * page_size
        rows = (
            await self.session.execute(
                stmt.order_by(WorkflowInstance.created_at.desc()).offset(offset).limit(page_size)
            )
        ).scalars().all()
        items = [await self._serialize_summary(row) for row in rows]
        return WorkflowListResponse(items=items, total=total, page=page, page_size=page_size)

    async def get_workflow(self, workflow_id: uuid.UUID, *, actor: User) -> WorkflowDetail:
        instance = (
            await self.session.execute(
                select(WorkflowInstance).where(WorkflowInstance.id == workflow_id)
            )
        ).scalar_one_or_none()
        if instance is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Workflow introuvable."
            )
        await assert_org_access(self.session, actor, instance.organization_id)
        return await self._serialize_detail(instance)

    async def list_steps(
        self, workflow_id: uuid.UUID, *, actor: User
    ) -> list[WorkflowStepItem]:
        detail = await self.get_workflow(workflow_id, actor=actor)
        return detail.steps

    async def list_transitions(
        self, workflow_id: uuid.UUID, *, actor: User
    ) -> list[WorkflowTransitionItem]:
        detail = await self.get_workflow(workflow_id, actor=actor)
        return detail.transitions

    async def _unmet_dependency_ids(self, step: WorkflowStep) -> list[str]:
        dep_ids = [uuid.UUID(str(dep)) for dep in (step.depends_on_step_ids or [])]
        external_ids: list[uuid.UUID] = []
        if step.orchestration_task_id is not None:
            task = (
                await self.session.execute(
                    select(OrchestrationTask).where(
                        OrchestrationTask.id == step.orchestration_task_id
                    )
                )
            ).scalar_one_or_none()
            if task is not None:
                external_ids = [
                    uuid.UUID(str(dep)) for dep in (task.external_dependency_ids or [])
                ]
        all_ids = dep_ids + external_ids
        if not all_ids:
            return []
        rows = (
            await self.session.execute(select(Mission).where(Mission.id.in_(all_ids)))
        ).scalars().all()
        status_map = {m.id: m.status for m in rows}
        return [str(dep_id) for dep_id in all_ids if status_map.get(dep_id) != "completed"]

    async def transition_step(
        self,
        *,
        workflow_id: uuid.UUID,
        step_id: uuid.UUID,
        payload: WorkflowStepTransitionRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> WorkflowStepTransitionResponse:
        instance = (
            await self.session.execute(
                select(WorkflowInstance).where(WorkflowInstance.id == workflow_id)
            )
        ).scalar_one_or_none()
        if instance is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Workflow introuvable."
            )
        await assert_org_access(self.session, actor, instance.organization_id)
        # Serialize all lifecycle operations of the underlying orchestration (manual
        # transitions, delegation, governance and deterministic recomputes).
        orchestration = (
            await self.session.execute(
                select(Orchestration)
                .where(Orchestration.id == instance.orchestration_id)
                .with_for_update()
            )
        ).scalar_one_or_none()

        if payload.idempotency_key:
            existing = (
                await self.session.execute(
                    select(WorkflowTransition).where(
                        WorkflowTransition.workflow_instance_id == instance.id,
                        WorkflowTransition.idempotency_key == payload.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return WorkflowStepTransitionResponse(
                    workflow=await self._serialize_detail(instance),
                    transition=await self._serialize_transition(existing),
                )

        step = (
            await self.session.execute(
                select(WorkflowStep).where(
                    WorkflowStep.id == step_id,
                    WorkflowStep.workflow_instance_id == instance.id,
                )
            )
        ).scalar_one_or_none()
        if step is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Étape de workflow introuvable."
            )

        corr_id = correlation_id_ctx.get()
        ok, reason = validate_preparation_transition(
            current_status=step.status, target_status=payload.target_status
        )
        if not ok:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="workflow.transition.denied",
                target_type="workflow_step",
                target_id=str(step.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={
                    "from": step.status,
                    "to": payload.target_status,
                    "reason": reason,
                },
            )
            await self.session.commit()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason)

        if payload.target_status == "READY":
            from app.modules.phase5.orchestrator import (
                active_assignment_for,
                is_mission_approved,
                is_valid_active_lead,
            )

            step_mission = (
                await self.session.execute(select(Mission).where(Mission.id == step.mission_id))
            ).scalar_one_or_none()
            if step_mission is not None and not await is_mission_approved(
                self.session, step_mission
            ):
                await self.audit.record(
                    actor_user_id=actor.id,
                    actor_type="user",
                    action="workflow.transition.denied",
                    target_type="workflow_step",
                    target_id=str(step.id),
                    status="denied",
                    correlation_id=corr_id,
                    ip_address=ip_address,
                    details={
                        "from": step.status,
                        "to": payload.target_status,
                        "reason": "mission_not_approved",
                        "mission_status": step_mission.status,
                    },
                )
                await self.session.commit()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Validation CEO requise avant le passage en READY.",
                )
            if step_mission is not None:
                active = await active_assignment_for(self.session, step_mission.id)
                assigned_agent = None
                if active is not None:
                    assigned_agent = (
                        await self.session.execute(
                            select(Agent).where(Agent.id == active.agent_id)
                        )
                    ).scalar_one_or_none()
                if not await is_valid_active_lead(assigned_agent, step_mission.department_id):
                    await self.audit.record(
                        actor_user_id=actor.id,
                        actor_type="user",
                        action="workflow.transition.denied",
                        target_type="workflow_step",
                        target_id=str(step.id),
                        status="denied",
                        correlation_id=corr_id,
                        ip_address=ip_address,
                        details={
                            "from": step.status,
                            "to": payload.target_status,
                            "reason": "no_valid_active_lead",
                        },
                    )
                    await self.session.commit()
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "Passage en READY refusé : aucun responsable Phase 1 actif "
                            "n'est assigné à cette tâche."
                        ),
                    )

        unmet = await self._unmet_dependency_ids(step)
        ready_ok, ready_reason = validate_ready_conditions(
            target_status=payload.target_status, unmet_dependency_ids=unmet
        )
        if not ready_ok:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="workflow.transition.denied",
                target_type="workflow_step",
                target_id=str(step.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={
                    "from": step.status,
                    "to": payload.target_status,
                    "unmet_dependencies": unmet,
                },
            )
            await self.session.commit()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ready_reason)

        previous = step.status
        step.status = payload.target_status
        if step.orchestration_task_id is not None:
            task = (
                await self.session.execute(
                    select(OrchestrationTask).where(
                        OrchestrationTask.id == step.orchestration_task_id
                    )
                )
            ).scalar_one_or_none()
            if task is not None:
                task.previous_status = task.status
                task.status = payload.target_status
                task.blocked_reason = (
                    (payload.reason.strip() or ready_reason or "Étape bloquée manuellement.")
                    if payload.target_status == "BLOCKED"
                    else ""
                )
                if payload.target_status == "READY":
                    now = datetime.now(UTC)
                    task.ready_at = task.ready_at or now
                    task.prepared_at = task.prepared_at or now

        transition = WorkflowTransition(
            workflow_instance_id=instance.id,
            workflow_step_id=step.id,
            from_status=previous,
            to_status=payload.target_status,
            trigger="manual_preparation_transition",
            reason=payload.reason.strip(),
            actor_user_id=actor.id,
            idempotency_key=payload.idempotency_key,
            details={"mission_id": str(step.mission_id)},
        )
        self.session.add(transition)
        await self.session.flush()

        steps = await self._steps_for(instance.id)
        instance.status = await self._workflow_status(steps)
        waves = [s.wave for s in steps if s.status not in {"COMPLETED", "CANCELLED"}]
        instance.current_wave = min(waves) if waves else 0
        if orchestration is not None:
            tasks = list(
                (
                    await self.session.execute(
                        select(OrchestrationTask).where(
                            OrchestrationTask.orchestration_id == orchestration.id
                        )
                    )
                ).scalars().all()
            )
            counts: dict[str, int] = defaultdict(int)
            for task in tasks:
                counts[task.status] += 1
            orchestration.task_count = len(tasks)
            orchestration.ready_count = counts["READY"]
            orchestration.blocked_count = counts["BLOCKED"]
            orchestration.pending_assignment_count = counts["PENDING_ASSIGNMENT"]
            orchestration.awaiting_approval_count = counts["AWAITING_APPROVAL"]
            orchestration.completed_count = counts["COMPLETED"]
            orchestration.cancelled_count = counts["CANCELLED"]
            orchestration.failed_count = counts["FAILED"]
            orchestration.status = compute_orchestration_status([t.status for t in tasks])
            orchestration.last_evaluated_at = datetime.now(UTC)

        event = await persist_event(
            self.session,
            event_type=(
                "workflow.blocked"
                if payload.target_status == "BLOCKED"
                else "workflow.transitioned"
            ),
            aggregate_type="workflow_instance",
            aggregate_id=str(instance.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "workflow_id": str(instance.id),
                "step_id": str(step.id),
                "mission_id": str(step.mission_id),
                "from_status": previous,
                "to_status": payload.target_status,
            },
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="workflow.transition",
            target_type="workflow_step",
            target_id=str(step.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"from": previous, "to": payload.target_status},
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=instance.organization_id,
                mission_id=step.mission_id,
                orchestration_id=instance.orchestration_id,
                event_type=f"workflow.step.{payload.target_status.lower()}",
                summary=f"Transition manuelle {previous} -> {payload.target_status}",
                details={"reason": payload.reason.strip()},
                actor_user_id=actor.id,
            )
        )
        await self.session.commit()
        await self.session.refresh(instance)
        await self.session.refresh(transition)
        await self._publish([event])
        return WorkflowStepTransitionResponse(
            workflow=await self._serialize_detail(instance),
            transition=await self._serialize_transition(transition),
        )
