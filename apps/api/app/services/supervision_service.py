from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.database.models.agent import Agent
from app.database.models.ai_budget import AiBudgetAccount
from app.database.models.collaboration import (
    AgentActivityEvent,
    AgentMessage,
    CollaborationRequest,
    GovernanceRequest,
    Orchestration,
    OrchestrationTask,
    TaskAssignment,
    WorkflowInstance,
)
from app.database.models.department import Department
from app.database.models.event import EventOutbox, EventRecord
from app.database.models.mission import Mission
from app.database.models.runtime_session import RuntimeSession
from app.database.models.user import User
from app.modules.orchestration.state_machine import ALL_MISSION_STATUSES
from app.modules.phase5.access import (
    assert_org_access,
    get_default_organization,
    is_ceo_user,
)
from app.schemas.events import EventEnvelope
from app.schemas.phase5 import (
    AgentSupervisionItem,
    SupervisionAgentsResponse,
    SupervisionOverview,
)


class SupervisionService:
    """Consolidated CEO supervision built exclusively from PostgreSQL facts."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings

    async def _count_group(self, model: Any, column: Any, org_condition: Any) -> dict[str, int]:
        stmt = select(column, func.count()).select_from(model)
        if org_condition is not None:
            stmt = stmt.where(org_condition)
        stmt = stmt.group_by(column)
        rows = (await self.session.execute(stmt)).fetchall()
        return {str(key): int(value) for key, value in rows}

    async def overview(self, *, actor: User) -> SupervisionOverview:
        org = await get_default_organization(self.session)
        await assert_org_access(self.session, actor, org.id)

        mission_counts = await self._count_group(
            Mission, Mission.status, Mission.organization_id == org.id
        )
        mission_by_status = {s: mission_counts.get(s, 0) for s in ALL_MISSION_STATUSES}

        orch_counts = await self._count_group(
            Orchestration, Orchestration.status, Orchestration.organization_id == org.id
        )
        workflow_counts = await self._count_group(
            WorkflowInstance, WorkflowInstance.status, WorkflowInstance.organization_id == org.id
        )
        task_counts = await self._count_group(
            OrchestrationTask, OrchestrationTask.status, OrchestrationTask.organization_id == org.id
        )

        missions_total = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(Mission).where(
                        Mission.organization_id == org.id
                    )
                )
            ).scalar_one()
        )
        active_assignments = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(TaskAssignment).where(
                        TaskAssignment.organization_id == org.id,
                        TaskAssignment.status == "ACTIVE",
                    )
                )
            ).scalar_one()
        )
        enabled_leads = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(Agent).where(
                        Agent.organization_id == org.id,
                        Agent.phase == 1,
                        Agent.is_lead.is_(True),
                        Agent.is_enabled.is_(True),
                    )
                )
            ).scalar_one()
        )
        specialists_total = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(Agent).where(
                        Agent.organization_id == org.id,
                        Agent.phase > 1,
                    )
                )
            ).scalar_one()
        )
        specialists_enabled = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(Agent).where(
                        Agent.organization_id == org.id,
                        Agent.phase > 1,
                        Agent.is_enabled.is_(True),
                    )
                )
            ).scalar_one()
        )
        pending_collabs = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(CollaborationRequest).where(
                        CollaborationRequest.organization_id == org.id,
                        CollaborationRequest.status == "PENDING",
                    )
                )
            ).scalar_one()
        )
        pending_governance = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(GovernanceRequest).where(
                        GovernanceRequest.organization_id == org.id,
                        GovernanceRequest.status == "PENDING",
                    )
                )
            ).scalar_one()
        )

        recent_events: list[EventEnvelope] = []
        if is_ceo_user(actor):
            event_rows = (
                await self.session.execute(
                    select(EventRecord)
                    .where(EventRecord.organization_id == org.id)
                    .order_by(EventRecord.sequence_id.desc())
                    .limit(20)
                )
            ).scalars().all()
            recent_events = [EventEnvelope.model_validate(row) for row in event_rows]

        orchestration_total = sum(orch_counts.values())
        workflows_total = sum(workflow_counts.values())

        awaiting_exec_auth = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(Mission).where(
                        Mission.organization_id == org.id,
                        Mission.execution_readiness == "awaiting_execution_auth",
                    )
                )
            ).scalar_one()
        )
        runtime_active = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(RuntimeSession).where(
                        RuntimeSession.organization_id == org.id,
                        RuntimeSession.lifecycle_state.in_(["STARTING", "RUNNING", "PAUSED"]),
                    )
                )
            ).scalar_one()
        )
        outbox_pending = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(EventOutbox).where(
                        EventOutbox.organization_id == org.id,
                        EventOutbox.status == "pending",
                    )
                )
            ).scalar_one()
        )
        outbox_failed = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(EventOutbox).where(
                        EventOutbox.organization_id == org.id,
                        EventOutbox.status == "failed",
                    )
                )
            ).scalar_one()
        )
        month_key = datetime.now(UTC).strftime("%Y-%m")
        budget_acct = (
            await self.session.execute(
                select(AiBudgetAccount).where(
                    AiBudgetAccount.organization_id == org.id,
                    AiBudgetAccount.period_month == month_key,
                )
            )
        ).scalar_one_or_none()
        budget_spent = float(budget_acct.spent_usd) if budget_acct is not None else 0.0
        budget_limit = float(self.settings.AI_MONTHLY_BUDGET_USD) if self.settings else 0.0
        exec_locked = not (self.settings.ANTIGRAVITY_RUNTIME_ENABLED if self.settings else False)

        return SupervisionOverview(
            organization_id=org.id,
            missions_total=missions_total,
            missions_by_status=mission_by_status,
            missions_preparing=mission_by_status.get("planned", 0)
            + mission_by_status.get("draft", 0),
            missions_awaiting_validation=mission_by_status.get("awaiting_approval", 0),
            missions_blocked=mission_by_status.get("blocked", 0),
            missions_ready_for_execution=task_counts.get("READY", 0),
            orchestrations_total=orchestration_total,
            orchestrations_by_status=orch_counts,
            workflows_total=workflows_total,
            workflows_by_status=workflow_counts,
            active_assignments=active_assignments,
            enabled_leads=enabled_leads,
            disabled_specialists=specialists_total - specialists_enabled,
            pending_collaborations=pending_collabs,
            pending_governance_requests=pending_governance,
            phase6_execution_locked=exec_locked,
            missions_awaiting_execution_auth=awaiting_exec_auth,
            runtime_sessions_active=runtime_active,
            outbox_pending_count=outbox_pending,
            outbox_failed_count=outbox_failed,
            budget_spent_usd=budget_spent,
            budget_limit_usd=budget_limit,
            recent_events=recent_events,
            counts_by_status_meta={
                "orchestration_tasks": task_counts,
                "phase_2_specialists_total": specialists_total,
                "phase_2_specialists_enabled": specialists_enabled,
            },
        )

    async def agents(self, *, actor: User) -> SupervisionAgentsResponse:
        org = await get_default_organization(self.session)
        await assert_org_access(self.session, actor, org.id)

        leads = (
            await self.session.execute(
                select(Agent)
                .where(
                    Agent.organization_id == org.id,
                    Agent.phase == 1,
                    Agent.is_enabled.is_(True),
                    Agent.is_lead.is_(True),
                )
                .order_by(Agent.slug.asc())
            )
        ).scalars().all()
        depts = {
            d.id: d
            for d in (
                await self.session.execute(
                    select(Department).where(Department.organization_id == org.id)
                )
            ).scalars().all()
        }

        specialists_total = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(Agent).where(
                        Agent.organization_id == org.id,
                        Agent.phase > 1,
                    )
                )
            ).scalar_one()
        )
        specialists_enabled = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(Agent).where(
                        Agent.organization_id == org.id,
                        Agent.phase > 1,
                        Agent.is_enabled.is_(True),
                    )
                )
            ).scalar_one()
        )

        items: list[AgentSupervisionItem] = []
        for lead in leads:
            dept = depts.get(lead.department_id)
            assigned_count = int(
                (
                    await self.session.execute(
                        select(func.count()).select_from(Mission).where(
                            Mission.organization_id == org.id,
                            Mission.assigned_agent_id == lead.id,
                        )
                    )
                ).scalar_one()
            )
            active_assign = int(
                (
                    await self.session.execute(
                        select(func.count()).select_from(TaskAssignment).where(
                            TaskAssignment.organization_id == org.id,
                            TaskAssignment.agent_id == lead.id,
                            TaskAssignment.status == "ACTIVE",
                        )
                    )
                ).scalar_one()
            )
            pending_incoming = int(
                (
                    await self.session.execute(
                        select(func.count()).select_from(CollaborationRequest).where(
                            CollaborationRequest.organization_id == org.id,
                            CollaborationRequest.target_agent_id == lead.id,
                            CollaborationRequest.status == "PENDING",
                        )
                    )
                ).scalar_one()
            )
            unread_messages = int(
                (
                    await self.session.execute(
                        select(func.count()).select_from(AgentMessage).where(
                            AgentMessage.organization_id == org.id,
                            AgentMessage.recipient_agent_id == lead.id,
                            AgentMessage.status == "SENT",
                        )
                    )
                ).scalar_one()
            )
            activity_rows = (
                await self.session.execute(
                    select(AgentActivityEvent)
                    .where(AgentActivityEvent.agent_id == lead.id)
                    .order_by(AgentActivityEvent.created_at.desc())
                    .limit(10)
                )
            ).scalars().all()
            items.append(
                AgentSupervisionItem(
                    id=lead.id,
                    slug=lead.slug,
                    display_name=lead.display_name,
                    role_title=lead.role_title,
                    department_id=lead.department_id,
                    department_slug=dept.slug if dept else "",
                    department_name=dept.name if dept else "",
                    is_lead=lead.is_lead,
                    is_enabled=lead.is_enabled,
                    phase=lead.phase,
                    declared_availability=lead.status,
                    responsibilities=list(lead.responsibilities or []),
                    assigned_missions_count=assigned_count,
                    active_assignments_count=active_assign,
                    pending_incoming_requests=pending_incoming,
                    unread_messages_count=unread_messages,
                    recent_activity=[
                        {
                            "id": str(ev.id),
                            "event_type": ev.event_type,
                            "summary": ev.summary,
                            "mission_id": str(ev.mission_id) if ev.mission_id else None,
                            "created_at": ev.created_at.isoformat(),
                        }
                        for ev in activity_rows
                    ],
                )
            )

        return SupervisionAgentsResponse(
            active_leads=items,
            disabled_specialists_count=specialists_total,
            disabled_specialists_enabled_count=specialists_enabled,
            note=(
                "Seuls les 5 responsables Phase 1 sont supervisés comme agents actifs. "
                "Les 18 spécialistes Phase 2 restent désactivés et non exécutables."
            ),
        )
