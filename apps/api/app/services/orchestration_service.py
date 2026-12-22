from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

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
    WorkflowInstance,
)
from app.database.models.department import Department
from app.database.models.mission import Mission
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.phase5.access import (
    accessible_organization_ids_subquery,
    assert_org_access,
)
from app.modules.phase5.constants import ORCHESTRATION_STATUSES
from app.modules.phase5.orchestrator import (
    build_deterministic_dag,
    collect_mission_subtree,
    compute_orchestration_status,
    is_mission_approved,
    is_valid_active_lead,
    load_dependency_edges,
)
from app.modules.phase5.workflow_builder import build_workflow_for_orchestration
from app.repositories.audit_repository import AuditRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.events import EventEnvelope
from app.schemas.phase5 import (
    OrchestrationCreateRequest,
    OrchestrationDetail,
    OrchestrationListResponse,
    OrchestrationSummary,
    OrchestrationTaskItem,
)


class OrchestrationService:
    """Deterministic Phase 5 orchestrator backed by PostgreSQL."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditRepository(session)
        self.org_repo = OrganizationRepository(session)

    async def _load_maps(
        self, org_id: uuid.UUID
    ) -> tuple[dict[uuid.UUID, Agent], dict[uuid.UUID, Department]]:
        agents = {a.id: a for a in await self.org_repo.list_agents(org_id)}
        depts = {d.id: d for d in await self.org_repo.list_departments(org_id)}
        return agents, depts

    async def _load_tasks(self, orchestration_id: uuid.UUID) -> list[OrchestrationTask]:
        rows = (
            await self.session.execute(
                select(OrchestrationTask)
                .where(OrchestrationTask.orchestration_id == orchestration_id)
                .order_by(
                    OrchestrationTask.wave.asc(),
                    OrchestrationTask.created_at.asc(),
                    OrchestrationTask.id.asc(),
                )
            )
        ).scalars().all()
        return list(rows)

    async def _load_missions(self, mission_ids: list[uuid.UUID]) -> dict[uuid.UUID, Mission]:
        if not mission_ids:
            return {}
        rows = (
            await self.session.execute(select(Mission).where(Mission.id.in_(mission_ids)))
        ).scalars().all()
        return {m.id: m for m in rows}

    async def _workflow_instance_for(
        self, orchestration_id: uuid.UUID
    ) -> WorkflowInstance | None:
        return (
            await self.session.execute(
                select(WorkflowInstance).where(
                    WorkflowInstance.orchestration_id == orchestration_id
                )
            )
        ).scalar_one_or_none()

    async def _task_agents_map(
        self, tasks: list[OrchestrationTask]
    ) -> dict[uuid.UUID, TaskAssignment]:
        mission_ids = [t.mission_id for t in tasks]
        if not mission_ids:
            return {}
        rows = (
            await self.session.execute(
                select(TaskAssignment).where(
                    TaskAssignment.mission_id.in_(mission_ids),
                    TaskAssignment.status == "ACTIVE",
                )
            )
        ).scalars().all()
        return {row.mission_id: row for row in rows}

    async def _serialize_tasks(
        self, orchestration: Orchestration, tasks: list[OrchestrationTask]
    ) -> list[OrchestrationTaskItem]:
        agents, _depts = await self._load_maps(orchestration.organization_id)
        missions = await self._load_missions([t.mission_id for t in tasks])
        active_assignments = await self._task_agents_map(tasks)
        items: list[OrchestrationTaskItem] = []
        for task in tasks:
            mission = missions.get(task.mission_id)
            agent_id = (
                active_assignments[task.mission_id].agent_id
                if task.mission_id in active_assignments
                else task.assigned_agent_id
            )
            agent = agents.get(agent_id) if agent_id else None
            items.append(
                OrchestrationTaskItem(
                    id=task.id,
                    orchestration_id=task.orchestration_id,
                    mission_id=task.mission_id,
                    mission_title=mission.title if mission else "",
                    mission_status=mission.status if mission else "",
                    mission_priority=mission.priority if mission else "normal",
                    status=task.status,
                    previous_status=task.previous_status,
                    assigned_agent_id=agent.id if agent else None,
                    assigned_agent_slug=agent.slug if agent else None,
                    assigned_agent_name=agent.display_name if agent else None,
                    wave=task.wave,
                    is_parallel=task.is_parallel,
                    dependency_ids=list(task.dependency_ids or []),
                    external_dependency_ids=list(task.external_dependency_ids or []),
                    blocked_reason=task.blocked_reason,
                    requires_ceo_approval=mission.requires_ceo_approval if mission else False,
                    ready_at=task.ready_at,
                    prepared_at=task.prepared_at,
                )
            )
        return items

    async def _serialize_summary(
        self,
        orchestration: Orchestration,
        *,
        mission: Mission | None = None,
        idempotent_replay: bool = False,
        workflow_instance_id: uuid.UUID | None = None,
    ) -> OrchestrationSummary:
        if mission is None:
            mission = (
                await self.session.execute(
                    select(Mission).where(Mission.id == orchestration.mission_id)
                )
            ).scalar_one()
        if workflow_instance_id is None:
            wi = await self._workflow_instance_for(orchestration.id)
            workflow_instance_id = wi.id if wi else None
        return OrchestrationSummary(
            id=orchestration.id,
            organization_id=orchestration.organization_id,
            mission_id=orchestration.mission_id,
            mission_title=mission.title,
            mission_status=mission.status,
            status=orchestration.status,
            strategy=orchestration.strategy,
            idempotency_key=orchestration.idempotency_key,
            created_by_user_id=orchestration.created_by_user_id,
            task_count=orchestration.task_count,
            ready_count=orchestration.ready_count,
            blocked_count=orchestration.blocked_count,
            pending_assignment_count=orchestration.pending_assignment_count,
            awaiting_approval_count=orchestration.awaiting_approval_count,
            completed_count=orchestration.completed_count,
            cancelled_count=orchestration.cancelled_count,
            failed_count=orchestration.failed_count,
            workflow_instance_id=workflow_instance_id,
            idempotent_replay=idempotent_replay,
            last_evaluated_at=orchestration.last_evaluated_at,
            created_at=orchestration.created_at,
            updated_at=orchestration.updated_at,
        )

    async def _serialize_detail(
        self,
        orchestration: Orchestration,
        *,
        idempotent_replay: bool = False,
    ) -> OrchestrationDetail:
        summary = await self._serialize_summary(
            orchestration, idempotent_replay=idempotent_replay
        )
        tasks = await self._serialize_tasks(orchestration, await self._load_tasks(orchestration.id))
        return OrchestrationDetail(**summary.model_dump(), tasks=tasks)

    async def _publish(self, events: list[EventEnvelope]) -> None:
        if not self.settings:
            return
        for ev in events:
            await publish_event_to_redis(ev, self.settings)

    async def _evaluate_nodes(
        self,
        *,
        orchestration: Orchestration,
        tasks: list[OrchestrationTask],
    ) -> dict[uuid.UUID, dict[str, Any]]:
        """Compute deterministic preparation status for every orchestration task."""
        missions = await self._load_missions([t.mission_id for t in tasks])
        edges = await load_dependency_edges(self.session, list(missions.keys()))
        deps_by_mission: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        for edge in edges:
            deps_by_mission[edge.mission_id].append(edge.depends_on_mission_id)
        all_dep_ids = {dep for deps in deps_by_mission.values() for dep in deps}
        dep_missions = await self._load_missions(list(all_dep_ids))
        active_assignments = await self._task_agents_map(tasks)
        agents, _depts = await self._load_maps(orchestration.organization_id)

        evaluations: dict[uuid.UUID, dict[str, Any]] = {}
        for task in tasks:
            mission = missions[task.mission_id]
            deps = deps_by_mission.get(mission.id, [])
            unmet_dep_ids = [
                str(dep_id)
                for dep_id in deps
                if dep_id not in dep_missions or dep_missions[dep_id].status != "completed"
            ]
            assignment = active_assignments.get(mission.id)
            agent = agents.get(assignment.agent_id) if assignment else None
            has_valid_assignment = await is_valid_active_lead(agent, mission.department_id)
            approved = await is_mission_approved(self.session, mission)

            blocked_reason = ""
            if mission.status == "cancelled":
                new_status = "CANCELLED"
            elif mission.status == "completed":
                new_status = "COMPLETED"
            elif mission.status == "failed":
                new_status = "FAILED"
            elif mission.status == "running":
                new_status = "IN_PROGRESS"
            elif mission.status == "blocked" or unmet_dep_ids:
                new_status = "BLOCKED"
                if unmet_dep_ids:
                    blocked_reason = f"{len(unmet_dep_ids)} dépendance(s) non satisfaite(s)."
                else:
                    blocked_reason = "Mission marquée bloquée."
            elif not approved:
                new_status = "AWAITING_APPROVAL"
            elif not has_valid_assignment:
                new_status = "PENDING_ASSIGNMENT"
            else:
                new_status = "READY"

            evaluations[mission.id] = {
                "status": new_status,
                "blocked_reason": blocked_reason,
                "agent_id": assignment.agent_id if assignment else None,
                "unmet_dependency_ids": unmet_dep_ids,
            }
        return evaluations

    def _compute_orchestration_status(self, tasks: list[OrchestrationTask]) -> str:
        return compute_orchestration_status([t.status for t in tasks])

    async def _apply_evaluations(
        self,
        *,
        orchestration: Orchestration,
        tasks: list[OrchestrationTask],
        evaluations: dict[uuid.UUID, dict[str, Any]],
        actor: User | None,
        correlation_id: str | None,
        trigger: str,
        persist_events: bool = True,
    ) -> list[EventEnvelope]:
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        events: list[EventEnvelope] = []
        changed: list[tuple[OrchestrationTask, str, str]] = []
        for task in tasks:
            evaluation = evaluations[task.mission_id]
            new_status = str(evaluation["status"])
            previous = task.status
            task.assigned_agent_id = evaluation["agent_id"]
            task.blocked_reason = str(evaluation["blocked_reason"])
            if new_status != previous:
                task.previous_status = previous
                task.status = new_status
                if new_status == "READY":
                    task.ready_at = now
                    task.prepared_at = now
                changed.append((task, previous, new_status))
            elif new_status == "READY" and task.ready_at is None:
                task.ready_at = now
                task.prepared_at = now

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
        orchestration.status = self._compute_orchestration_status(tasks)
        orchestration.last_evaluated_at = now

        # Sync workflow steps inside the same transaction.
        from app.services.workflow_service import WorkflowService

        workflow_service = WorkflowService(session=self.session, settings=self.settings)
        workflow_events = await workflow_service.sync_from_orchestration(
            orchestration=orchestration,
            tasks=tasks,
            actor=actor,
            correlation_id=correlation_id,
            trigger=trigger,
            persist_events=persist_events,
        )
        events.extend(workflow_events)

        if persist_events:
            for task, previous, new_status in changed:
                if new_status == "READY":
                    events.append(
                        await persist_event(
                            self.session,
                            event_type="task.ready",
                            aggregate_type="orchestration_task",
                            aggregate_id=str(task.id),
                            actor_id=str(actor.id) if actor else None,
                            correlation_id=correlation_id,
                            payload={
                                "mission_id": str(task.mission_id),
                                "orchestration_id": str(orchestration.id),
                                "previous_status": previous,
                                "status": new_status,
                                "wave": task.wave,
                            },
                        )
                    )
                elif new_status == "BLOCKED":
                    events.append(
                        await persist_event(
                            self.session,
                            event_type="task.blocked",
                            aggregate_type="orchestration_task",
                            aggregate_id=str(task.id),
                            actor_id=str(actor.id) if actor else None,
                            correlation_id=correlation_id,
                            payload={
                                "mission_id": str(task.mission_id),
                                "orchestration_id": str(orchestration.id),
                                "previous_status": previous,
                                "status": new_status,
                                "reason": task.blocked_reason,
                            },
                        )
                    )
                self.session.add(
                    AgentActivityEvent(
                        organization_id=orchestration.organization_id,
                        agent_id=task.assigned_agent_id,
                        mission_id=task.mission_id,
                        orchestration_id=orchestration.id,
                        event_type=f"task.{new_status.lower()}",
                        summary=f"Tâche {previous} -> {new_status}",
                        details={"previous_status": previous, "status": new_status},
                        actor_user_id=actor.id if actor else None,
                    )
                )
        return events

    async def initialize_orchestration(
        self,
        *,
        payload: OrchestrationCreateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> OrchestrationDetail:
        corr_id = correlation_id_ctx.get()
        # Lock the root mission row so concurrent initialization requests serialize and
        # cannot create two active orchestrations for the same mission.
        mission = (
            await self.session.execute(
                select(Mission).where(Mission.id == payload.mission_id).with_for_update()
            )
        ).scalar_one_or_none()
        if mission is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission introuvable."
            )
        org_id = mission.organization_id
        await assert_org_access(self.session, actor, org_id)

        existing = (
            await self.session.execute(
                select(Orchestration).where(Orchestration.mission_id == mission.id)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return await self._serialize_detail(existing, idempotent_replay=True)

        if payload.idempotency_key:
            by_key = (
                await self.session.execute(
                    select(Orchestration).where(
                        Orchestration.organization_id == org_id,
                        Orchestration.idempotency_key == payload.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if by_key is not None:
                if by_key.mission_id != mission.id:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Clé d'idempotence déjà utilisée pour une autre mission.",
                    )
                return await self._serialize_detail(by_key, idempotent_replay=True)

        if not await is_mission_approved(self.session, mission):
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="orchestration.initialize.denied",
                target_type="mission",
                target_id=str(mission.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"reason": "mission_not_approved", "mission_status": mission.status},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Orchestration refusée : la mission n'est pas approuvée.",
            )

        root_agent = (
            await self.session.execute(select(Agent).where(Agent.id == mission.assigned_agent_id))
        ).scalar_one_or_none()
        if not await is_valid_active_lead(root_agent, mission.department_id):
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="orchestration.initialize.denied",
                target_type="mission",
                target_id=str(mission.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"reason": "no_valid_responsible"},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Orchestration refusée : aucun responsable habilité pour la mission.",
            )

        subtree = await collect_mission_subtree(self.session, mission)
        edges = await load_dependency_edges(self.session, [m.id for m in subtree])
        try:
            nodes = build_deterministic_dag(subtree, edges)
        except ValueError as exc:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="orchestration.initialize.denied",
                target_type="mission",
                target_id=str(mission.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"reason": "invalid_dag", "detail": str(exc)},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="DAG invalide : cycle détecté dans les dépendances.",
            ) from exc

        orchestration = Orchestration(
            organization_id=org_id,
            mission_id=mission.id,
            status="ACTIVE",
            strategy=payload.strategy,
            idempotency_key=payload.idempotency_key,
            created_by_user_id=actor.id,
            state_payload={
                "waves": sorted({n.wave for n in nodes}),
                "mission_ids": [str(n.mission.id) for n in nodes],
                "strategy": payload.strategy,
            },
        )
        self.session.add(orchestration)
        await self.session.flush()

        # Ensure an active assignment record exists for each mission with a valid lead.
        agents, _depts = await self._load_maps(org_id)
        tasks_by_mission: dict[uuid.UUID, OrchestrationTask] = {}
        for node in nodes:
            task = OrchestrationTask(
                organization_id=org_id,
                orchestration_id=orchestration.id,
                mission_id=node.mission.id,
                status="PENDING_ASSIGNMENT",
                assigned_agent_id=node.mission.assigned_agent_id,
                wave=node.wave,
                is_parallel=node.is_parallel,
                dependency_ids=list(node.dependency_ids),
                external_dependency_ids=list(node.external_dependency_ids),
            )
            self.session.add(task)
            await self.session.flush()
            tasks_by_mission[node.mission.id] = task

            active = (
                await self.session.execute(
                    select(TaskAssignment).where(
                        TaskAssignment.mission_id == node.mission.id,
                        TaskAssignment.status == "ACTIVE",
                    )
                )
            ).scalar_one_or_none()
            if active is None:
                agent = agents.get(node.mission.assigned_agent_id)
                if await is_valid_active_lead(agent, node.mission.department_id):
                    self.session.add(
                        TaskAssignment(
                            organization_id=org_id,
                            mission_id=node.mission.id,
                            orchestration_task_id=task.id,
                            agent_id=node.mission.assigned_agent_id,
                            department_id=node.mission.department_id,
                            assigned_by_user_id=actor.id,
                            status="ACTIVE",
                            reason="Attribution initiale Awa / plan approuvé.",
                        )
                    )
        await self.session.flush()

        _definition, instance, _steps = await build_workflow_for_orchestration(
            self.session,
            orchestration=orchestration,
            nodes=nodes,
            tasks_by_mission=tasks_by_mission,
            name=f"Workflow · {mission.title}",
        )

        tasks = await self._load_tasks(orchestration.id)
        evaluations = await self._evaluate_nodes(orchestration=orchestration, tasks=tasks)
        events = await self._apply_evaluations(
            orchestration=orchestration,
            tasks=tasks,
            evaluations=evaluations,
            actor=actor,
            correlation_id=corr_id,
            trigger="orchestration_initialized",
            persist_events=True,
        )

        events.append(
            await persist_event(
                self.session,
                event_type="orchestration.created",
                aggregate_type="orchestration",
                aggregate_id=str(orchestration.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={
                    "mission_id": str(mission.id),
                    "strategy": payload.strategy,
                    "task_count": len(tasks),
                    "status": orchestration.status,
                },
            )
        )
        events.append(
            await persist_event(
                self.session,
                event_type="workflow.created",
                aggregate_type="workflow_instance",
                aggregate_id=str(instance.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={
                    "orchestration_id": str(orchestration.id),
                    "mission_id": str(mission.id),
                    "step_count": len(tasks),
                },
            )
        )

        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="orchestration.created",
            target_type="orchestration",
            target_id=str(orchestration.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "mission_id": str(mission.id),
                "strategy": payload.strategy,
                "task_count": len(tasks),
                "workflow_instance_id": str(instance.id),
            },
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=org_id,
                agent_id=mission.assigned_agent_id,
                mission_id=mission.id,
                orchestration_id=orchestration.id,
                event_type="orchestration.created",
                summary=f"Orchestration initialisée pour '{mission.title}'.",
                details={"task_count": len(tasks), "strategy": payload.strategy},
                actor_user_id=actor.id,
            )
        )
        await self.session.commit()
        await self._publish(events)
        await self.session.refresh(orchestration)
        return await self._serialize_detail(orchestration)

    async def recompute_orchestration(
        self,
        *,
        orchestration: Orchestration,
        actor: User | None,
        ip_address: str | None = None,
        trigger: str = "manual_recompute",
        commit: bool = True,
        publish: bool = True,
    ) -> list[EventEnvelope]:
        tasks = await self._load_tasks(orchestration.id)
        evaluations = await self._evaluate_nodes(orchestration=orchestration, tasks=tasks)
        corr_id = correlation_id_ctx.get()
        events = await self._apply_evaluations(
            orchestration=orchestration,
            tasks=tasks,
            evaluations=evaluations,
            actor=actor,
            correlation_id=corr_id,
            trigger=trigger,
            persist_events=True,
        )
        events.append(
            await persist_event(
                self.session,
                event_type="orchestration.updated",
                aggregate_type="orchestration",
                aggregate_id=str(orchestration.id),
                actor_id=str(actor.id) if actor else None,
                correlation_id=corr_id,
                payload={
                    "status": orchestration.status,
                    "ready_count": orchestration.ready_count,
                    "blocked_count": orchestration.blocked_count,
                },
            )
        )
        if actor is not None:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action=f"orchestration.{trigger}",
                target_type="orchestration",
                target_id=str(orchestration.id),
                status="success",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={
                    "status": orchestration.status,
                    "ready_count": orchestration.ready_count,
                    "blocked_count": orchestration.blocked_count,
                },
            )
        if commit:
            await self.session.commit()
            if publish:
                await self._publish(events)
        else:
            # Callers committing in a wider transaction must publish after their commit.
            pass
        return events

    async def list_orchestrations(
        self,
        *,
        actor: User,
        status_filter: str | None = None,
        mission_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> OrchestrationListResponse:
        org_ids = accessible_organization_ids_subquery(actor)
        stmt = select(Orchestration)
        count_stmt = select(func.count()).select_from(Orchestration)
        filters = []
        if org_ids is not None:
            filters.append(Orchestration.organization_id.in_(org_ids))
        if status_filter:
            if status_filter not in ORCHESTRATION_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Statut d'orchestration invalide.",
                )
            filters.append(Orchestration.status == status_filter)
        if mission_id:
            filters.append(Orchestration.mission_id == mission_id)
        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one())
        offset = (page - 1) * page_size
        rows = (
            await self.session.execute(
                stmt.order_by(Orchestration.created_at.desc())
                .offset(offset)
                .limit(page_size)
            )
        ).scalars().all()
        items = [await self._serialize_summary(row) for row in rows]
        return OrchestrationListResponse(items=items, total=total, page=page, page_size=page_size)

    async def get_orchestration(
        self, orchestration_id: uuid.UUID, *, actor: User
    ) -> OrchestrationDetail:
        orchestration = (
            await self.session.execute(
                select(Orchestration).where(Orchestration.id == orchestration_id)
            )
        ).scalar_one_or_none()
        if orchestration is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Orchestration introuvable."
            )
        await assert_org_access(self.session, actor, orchestration.organization_id)
        return await self._serialize_detail(orchestration)

    async def get_by_mission(self, mission_id: uuid.UUID, *, actor: User) -> OrchestrationDetail:
        orchestration = (
            await self.session.execute(
                select(Orchestration).where(Orchestration.mission_id == mission_id)
            )
        ).scalar_one_or_none()
        if orchestration is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Orchestration introuvable."
            )
        await assert_org_access(self.session, actor, orchestration.organization_id)
        return await self._serialize_detail(orchestration)

    async def recompute_by_id(
        self,
        orchestration_id: uuid.UUID,
        *,
        actor: User,
        ip_address: str | None = None,
    ) -> OrchestrationDetail:
        orchestration = (
            await self.session.execute(
                select(Orchestration)
                .where(Orchestration.id == orchestration_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if orchestration is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Orchestration introuvable."
            )
        await assert_org_access(self.session, actor, orchestration.organization_id)
        await self.recompute_orchestration(
            orchestration=orchestration,
            actor=actor,
            ip_address=ip_address,
            trigger="manual_recompute",
        )
        await self.session.refresh(orchestration)
        return await self._serialize_detail(orchestration)
