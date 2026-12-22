from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.collaboration import (
    AgentActivityEvent,
    CollaborationRequest,
    GovernanceRequest,
    Orchestration,
    OrchestrationTask,
)
from app.database.models.mission import Mission, MissionLog
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.identity.permissions import AI_AGENT_ROLES
from app.modules.orchestration.state_machine import validate_mission_transition
from app.modules.phase5.access import (
    accessible_organization_ids_subquery,
    assert_org_access,
    is_ceo_user,
)
from app.modules.phase5.constants import GOVERNANCE_STATUSES
from app.repositories.audit_repository import AuditRepository
from app.schemas.events import EventEnvelope
from app.schemas.phase5 import (
    GovernanceDecisionRequest,
    GovernanceDecisionResponse,
    GovernanceListResponse,
    GovernanceRequestItem,
    MissionActionRequest,
    MissionActionResponse,
)


class GovernanceService:
    """CEO-controlled governance: approvals, refusals, block/unblock/cancel, audit trail."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditRepository(session)

    async def _publish(self, events: list[EventEnvelope]) -> None:
        if not self.settings:
            return
        for ev in events:
            await publish_event_to_redis(ev, self.settings)

    def _require_ceo(self, actor: User) -> None:
        if actor.role.lower() in AI_AGENT_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Action de gouvernance interdite à une identité agent IA.",
            )
        if not is_ceo_user(actor):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Validation CEO requise pour cette action de gouvernance.",
            )

    async def _serialize(
        self, rows: list[GovernanceRequest]
    ) -> list[GovernanceRequestItem]:
        if not rows:
            return []
        mission_ids = {r.mission_id for r in rows if r.mission_id}
        missions = {}
        if mission_ids:
            missions = {
                m.id: m
                for m in (
                    await self.session.execute(
                        select(Mission).where(Mission.id.in_(mission_ids))
                    )
                ).scalars().all()
            }
        items: list[GovernanceRequestItem] = []
        for row in rows:
            mission = missions.get(row.mission_id) if row.mission_id else None
            items.append(
                GovernanceRequestItem(
                    id=row.id,
                    organization_id=row.organization_id,
                    mission_id=row.mission_id,
                    mission_title=mission.title if mission else None,
                    collaboration_request_id=row.collaboration_request_id,
                    request_type=row.request_type,
                    status=row.status,
                    requested_by_user_id=row.requested_by_user_id,
                    requested_by_agent_id=row.requested_by_agent_id,
                    decided_by_user_id=row.decided_by_user_id,
                    payload=dict(row.payload or {}),
                    reason=row.reason,
                    decision_reason=row.decision_reason,
                    idempotency_key=row.idempotency_key,
                    decided_at=row.decided_at,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                )
            )
        return items

    async def _serialize_one(self, row: GovernanceRequest) -> GovernanceRequestItem:
        return (await self._serialize([row]))[0]

    async def list_requests(
        self,
        *,
        actor: User,
        status_filter: str | None = None,
        request_type: str | None = None,
        mission_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> GovernanceListResponse:
        org_ids = accessible_organization_ids_subquery(actor)
        stmt = select(GovernanceRequest)
        count_stmt = select(func.count()).select_from(GovernanceRequest)
        filters = []
        if org_ids is not None:
            filters.append(GovernanceRequest.organization_id.in_(org_ids))
        if status_filter:
            if status_filter not in GOVERNANCE_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Statut de gouvernance invalide.",
                )
            filters.append(GovernanceRequest.status == status_filter)
        if request_type:
            filters.append(GovernanceRequest.request_type == request_type)
        if mission_id:
            filters.append(GovernanceRequest.mission_id == mission_id)
        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one())
        offset = (page - 1) * page_size
        rows = list(
            (
                await self.session.execute(
                    stmt.order_by(GovernanceRequest.created_at.desc())
                    .offset(offset)
                    .limit(page_size)
                )
            ).scalars().all()
        )
        counts = {s: 0 for s in GOVERNANCE_STATUSES}
        count_by_stmt = select(GovernanceRequest.status, func.count()).group_by(
            GovernanceRequest.status
        )
        if org_ids is not None:
            count_by_stmt = count_by_stmt.where(GovernanceRequest.organization_id.in_(org_ids))
        for status_value, cnt in (await self.session.execute(count_by_stmt)).fetchall():
            if str(status_value) in counts:
                counts[str(status_value)] = int(cnt)
        return GovernanceListResponse(
            items=await self._serialize(rows),
            total=total,
            page=page,
            page_size=page_size,
            counts_by_status=counts,
        )

    async def _get_request(
        self, request_id: uuid.UUID, *, for_update: bool = False
    ) -> GovernanceRequest:
        stmt = select(GovernanceRequest).where(GovernanceRequest.id == request_id)
        if for_update:
            stmt = stmt.with_for_update()
        row = (await self.session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demande de gouvernance introuvable.",
            )
        return row

    async def decide(
        self,
        *,
        request_id: uuid.UUID,
        payload: GovernanceDecisionRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> GovernanceDecisionResponse:
        self._require_ceo(actor)
        request = await self._get_request(request_id, for_update=True)
        await assert_org_access(self.session, actor, request.organization_id)
        corr_id = correlation_id_ctx.get()
        if request.status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Demande déjà traitée (statut '{request.status}').",
            )

        approved = payload.decision == "approve"
        now = datetime.now(UTC)
        request.status = "APPROVED" if approved else "REJECTED"
        request.decided_by_user_id = actor.id
        request.decided_at = now
        request.decision_reason = payload.reason.strip()

        collaboration_status: str | None = None
        events: list[EventEnvelope] = []
        if request.collaboration_request_id is not None:
            collab = (
                await self.session.execute(
                    select(CollaborationRequest).where(
                        CollaborationRequest.id == request.collaboration_request_id
                    )
                )
            ).scalar_one_or_none()
            if collab is not None:
                if approved:
                    collab.approval_status = "APPROVED"
                else:
                    collab.approval_status = "REJECTED"
                    if collab.status == "PENDING":
                        collab.status = "REJECTED"
                        collab.decided_by_user_id = actor.id
                        collab.decision_reason = payload.reason.strip()
                        collab.responded_at = now
                        events.append(
                            await persist_event(
                                self.session,
                                event_type="collaboration.rejected",
                                aggregate_type="collaboration_request",
                                aggregate_id=str(collab.id),
                                actor_id=str(actor.id),
                                correlation_id=corr_id,
                                payload={
                                    "collaboration_id": str(collab.id),
                                    "mission_id": str(collab.mission_id),
                                    "reason": "governance_rejected",
                                },
                            )
                        )
                collaboration_status = collab.status

        events.append(
            await persist_event(
                self.session,
                event_type="governance.approved" if approved else "governance.rejected",
                aggregate_type="governance_request",
                aggregate_id=str(request.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={
                    "request_id": str(request.id),
                    "request_type": request.request_type,
                    "mission_id": str(request.mission_id) if request.mission_id else None,
                    "decision": request.status,
                },
            )
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="governance.approved" if approved else "governance.rejected",
            target_type="governance_request",
            target_id=str(request.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "request_type": request.request_type,
                "reason": payload.reason.strip(),
                "mission_id": str(request.mission_id) if request.mission_id else None,
            },
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=request.organization_id,
                agent_id=request.requested_by_agent_id,
                mission_id=request.mission_id,
                event_type="governance.approved" if approved else "governance.rejected",
                summary=f"Demande {request.request_type} {request.status.lower()} par le CEO.",
                details={"governance_request_id": str(request.id)},
                actor_user_id=actor.id,
            )
        )
        await self.session.commit()
        await self.session.refresh(request)
        await self._publish(events)
        return GovernanceDecisionResponse(
            request=await self._serialize_one(request),
            collaboration_status=collaboration_status,
        )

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

    async def _recompute_orchestration_for(
        self, mission: Mission, actor: User, ip_address: str | None
    ) -> list[EventEnvelope]:
        orchestration = (
            await self.session.execute(
                select(Orchestration)
                .where(
                    (Orchestration.mission_id == mission.id)
                    | (
                        Orchestration.id.in_(
                            select(OrchestrationTask.orchestration_id).where(
                                OrchestrationTask.mission_id == mission.id
                            )
                        )
                    )
                )
                .with_for_update()
            )
        ).scalars().first()
        if orchestration is None:
            return []
        from app.services.orchestration_service import OrchestrationService

        service = OrchestrationService(self.session, self.settings)
        tasks = await service._load_tasks(orchestration.id)  # noqa: SLF001
        evaluations = await service._evaluate_nodes(  # noqa: SLF001
            orchestration=orchestration, tasks=tasks
        )
        return await service._apply_evaluations(  # noqa: SLF001
            orchestration=orchestration,
            tasks=tasks,
            evaluations=evaluations,
            actor=actor,
            correlation_id=correlation_id_ctx.get(),
            trigger="governance_action",
            persist_events=True,
        )

    async def _mission_action(
        self,
        *,
        mission_id: uuid.UUID,
        payload: MissionActionRequest,
        actor: User,
        action: str,
        target_status: str,
        request_type: str,
        event_type: str,
        ip_address: str | None,
    ) -> MissionActionResponse:
        self._require_ceo(actor)
        mission = await self._get_mission(mission_id, for_update=True)
        await assert_org_access(self.session, actor, mission.organization_id)
        corr_id = correlation_id_ctx.get()
        previous = mission.status
        ok, reason = validate_mission_transition(
            current_status=previous,
            target_status=target_status,
            reopen=False,
        )
        if action == "block" and target_status == "blocked" and previous == "planned":
            ok, reason = True, None
        if not ok:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action=f"governance.mission.{action}.denied",
                target_type="mission",
                target_id=str(mission.id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"from": previous, "to": target_status, "reason": reason},
            )
            await self.session.commit()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=reason)

        mission.status = target_status
        now = datetime.now(UTC)
        governance_request = GovernanceRequest(
            organization_id=mission.organization_id,
            mission_id=mission.id,
            request_type=request_type,
            status="APPROVED",
            requested_by_user_id=actor.id,
            decided_by_user_id=actor.id,
            payload={"previous_status": previous, "new_status": target_status},
            reason=payload.reason.strip(),
            decision_reason=payload.reason.strip(),
            decided_at=now,
        )
        self.session.add(governance_request)
        await self.session.flush()

        self.session.add(
            MissionLog(
                mission_id=mission.id,
                entry_type="status_change",
                from_status=previous,
                to_status=target_status,
                actor_user_id=actor.id,
                message=payload.reason.strip(),
                details={"governance_action": action},
            )
        )
        events: list[EventEnvelope] = [
            await persist_event(
                self.session,
                event_type=event_type,
                aggregate_type="mission",
                aggregate_id=str(mission.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={
                    "mission_id": str(mission.id),
                    "title": mission.title,
                    "from_status": previous,
                    "to_status": target_status,
                    "action": action,
                },
            ),
            await persist_event(
                self.session,
                event_type="governance.approved",
                aggregate_type="governance_request",
                aggregate_id=str(governance_request.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={
                    "request_id": str(governance_request.id),
                    "request_type": request_type,
                    "mission_id": str(mission.id),
                    "action": action,
                },
            ),
        ]
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action=f"governance.mission.{action}",
            target_type="mission",
            target_id=str(mission.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "from": previous,
                "to": target_status,
                "reason": payload.reason.strip(),
            },
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=mission.organization_id,
                agent_id=mission.assigned_agent_id,
                mission_id=mission.id,
                event_type=f"mission.{action}",
                summary=f"Mission {action} : {previous} -> {target_status}",
                details={"reason": payload.reason.strip()},
                actor_user_id=actor.id,
            )
        )
        await self.session.flush()
        events.extend(await self._recompute_orchestration_for(mission, actor, ip_address))
        await self.session.commit()
        await self.session.refresh(governance_request)
        await self._publish(events)
        return MissionActionResponse(
            mission_id=mission.id,
            previous_status=previous,
            new_status=target_status,
            governance_request=await self._serialize_one(governance_request),
        )

    async def block_mission(
        self,
        *,
        mission_id: uuid.UUID,
        payload: MissionActionRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> MissionActionResponse:
        return await self._mission_action(
            mission_id=mission_id,
            payload=payload,
            actor=actor,
            action="block",
            target_status="blocked",
            request_type="MISSION_BLOCK",
            event_type="mission.status_changed",
            ip_address=ip_address,
        )

    async def unblock_mission(
        self,
        *,
        mission_id: uuid.UUID,
        payload: MissionActionRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> MissionActionResponse:
        return await self._mission_action(
            mission_id=mission_id,
            payload=payload,
            actor=actor,
            action="unblock",
            target_status="queued",
            request_type="MISSION_UNBLOCK",
            event_type="mission.status_changed",
            ip_address=ip_address,
        )

    async def cancel_mission(
        self,
        *,
        mission_id: uuid.UUID,
        payload: MissionActionRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> MissionActionResponse:
        return await self._mission_action(
            mission_id=mission_id,
            payload=payload,
            actor=actor,
            action="cancel",
            target_status="cancelled",
            request_type="MISSION_CANCEL",
            event_type="mission.cancelled",
            ip_address=ip_address,
        )
