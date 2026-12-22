from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.agent import Agent
from app.database.models.collaboration import (
    AgentActivityEvent,
    CollaborationRequest,
    GovernanceRequest,
)
from app.database.models.mission import Mission
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.phase5.access import (
    accessible_organization_ids_subquery,
    assert_org_access,
    is_ceo_user,
)
from app.modules.phase5.constants import (
    COLLABORATION_STATUSES,
    UNAVAILABLE_AGENT_STATUSES,
)
from app.repositories.audit_repository import AuditRepository
from app.schemas.events import EventEnvelope
from app.schemas.phase5 import (
    CollaborationCreateRequest,
    CollaborationListResponse,
    CollaborationRequestItem,
    CollaborationRespondRequest,
    MessageCreateRequest,
)
from app.services.communication_service import CommunicationService


class CollaborationService:
    """Governed collaboration request lifecycle. No LLM or agent execution is triggered."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings
        self.audit = AuditRepository(session)

    async def _publish(self, events: list[EventEnvelope]) -> None:
        if not self.settings:
            return
        for ev in events:
            await publish_event_to_redis(ev, self.settings)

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
        if not (agent.phase == 1 and agent.is_enabled and agent.is_lead):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Agent '{agent.slug}' non autorisé : seuls les responsables Phase 1 "
                    "activés peuvent collaborer."
                ),
            )
        if agent.status.lower() in UNAVAILABLE_AGENT_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Agent '{agent.slug}' indisponible pour collaboration "
                    f"(statut déclaré '{agent.status}')."
                ),
            )
        return agent

    async def _serialize(
        self, rows: list[CollaborationRequest]
    ) -> list[CollaborationRequestItem]:
        if not rows:
            return []
        mission_ids = {r.mission_id for r in rows}
        agent_ids = {
            agent_id
            for r in rows
            for agent_id in (r.requester_agent_id, r.target_agent_id)
            if agent_id
        }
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
        collab_ids = [r.id for r in rows]
        governance_rows = (
            await self.session.execute(
                select(GovernanceRequest).where(
                    GovernanceRequest.collaboration_request_id.in_(collab_ids)
                )
            )
        ).scalars().all()
        governance_by_collab = {
            g.collaboration_request_id: g.id for g in governance_rows if g.collaboration_request_id
        }
        items: list[CollaborationRequestItem] = []
        for row in rows:
            mission = missions.get(row.mission_id)
            requester = agents.get(row.requester_agent_id)
            target = agents.get(row.target_agent_id)
            items.append(
                CollaborationRequestItem(
                    id=row.id,
                    organization_id=row.organization_id,
                    mission_id=row.mission_id,
                    mission_title=mission.title if mission else "",
                    requester_agent_id=row.requester_agent_id,
                    requester_agent_slug=requester.slug if requester else "",
                    requester_agent_name=requester.display_name if requester else "",
                    target_agent_id=row.target_agent_id,
                    target_agent_slug=target.slug if target else "",
                    target_agent_name=target.display_name if target else "",
                    request_message_id=row.request_message_id,
                    response_message_id=row.response_message_id,
                    status=row.status,
                    approval_status=row.approval_status,
                    requires_ceo_approval=row.requires_ceo_approval,
                    scope=row.scope,
                    requested_by_user_id=row.requested_by_user_id,
                    decided_by_user_id=row.decided_by_user_id,
                    decision_reason=row.decision_reason,
                    governance_request_id=governance_by_collab.get(row.id),
                    responded_at=row.responded_at,
                    expires_at=row.expires_at,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                )
            )
        return items

    async def get_collaboration(
        self, collaboration_id: uuid.UUID, *, actor: User
    ) -> CollaborationRequestItem:
        row = (
            await self.session.execute(
                select(CollaborationRequest).where(
                    CollaborationRequest.id == collaboration_id
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demande de collaboration introuvable.",
            )
        await assert_org_access(self.session, actor, row.organization_id)
        return (await self._serialize([row]))[0]

    async def create_collaboration(
        self,
        *,
        payload: CollaborationCreateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> CollaborationRequestItem:
        mission = (
            await self.session.execute(
                select(Mission).where(Mission.id == payload.mission_id).with_for_update()
            )
        ).scalar_one_or_none()
        if mission is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission introuvable."
            )
        await assert_org_access(self.session, actor, mission.organization_id)
        corr_id = correlation_id_ctx.get()

        if payload.idempotency_key:
            existing = (
                await self.session.execute(
                    select(CollaborationRequest).where(
                        CollaborationRequest.organization_id == mission.organization_id,
                        CollaborationRequest.idempotency_key == payload.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return (await self._serialize([existing]))[0]

        requester = await self._resolve_agent(
            mission.organization_id, payload.requester_agent_slug
        )
        target = await self._resolve_agent(mission.organization_id, payload.target_agent_slug)
        if requester.id == target.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Un agent ne peut pas demander une collaboration avec lui-même.",
            )

        requires_approval = (
            payload.requires_ceo_approval or requester.department_id != target.department_id
        )
        comm_service = CommunicationService(self.session, self.settings)
        message, events = await comm_service.send_message_no_commit(
            payload=MessageCreateRequest(
                mission_id=mission.id,
                sender_agent_slug=requester.slug,
                recipient_agent_slug=target.slug,
                message_type="COLLABORATION_REQUEST",
                content=payload.scope.strip(),
                structured_payload={
                    "collaboration_scope": payload.scope.strip(),
                    "requires_ceo_approval": requires_approval,
                },
                correlation_id=corr_id,
                idempotency_key=(
                    f"{payload.idempotency_key}:msg" if payload.idempotency_key else None
                ),
            ),
            actor=actor,
        )

        collab = CollaborationRequest(
            organization_id=mission.organization_id,
            mission_id=mission.id,
            requester_agent_id=requester.id,
            target_agent_id=target.id,
            request_message_id=message.id,
            status="PENDING",
            approval_status="PENDING" if requires_approval else "NOT_REQUIRED",
            requires_ceo_approval=requires_approval,
            scope=payload.scope.strip(),
            requested_by_user_id=actor.id,
            idempotency_key=payload.idempotency_key,
        )
        self.session.add(collab)
        await self.session.flush()

        if requires_approval:
            governance = GovernanceRequest(
                organization_id=mission.organization_id,
                mission_id=mission.id,
                collaboration_request_id=collab.id,
                request_type="COLLABORATION_APPROVAL",
                status="PENDING",
                requested_by_user_id=actor.id,
                requested_by_agent_id=requester.id,
                payload={
                    "collaboration_id": str(collab.id),
                    "requester_agent_slug": requester.slug,
                    "target_agent_slug": target.slug,
                    "scope": collab.scope,
                },
                reason=collab.scope,
                idempotency_key=(
                    f"{payload.idempotency_key}:gov" if payload.idempotency_key else None
                ),
            )
            self.session.add(governance)
            await self.session.flush()
            events.append(
                await persist_event(
                    self.session,
                    event_type="governance.approval_required",
                    aggregate_type="governance_request",
                    aggregate_id=str(governance.id),
                    actor_id=str(actor.id),
                    correlation_id=corr_id,
                    payload={
                        "request_type": "COLLABORATION_APPROVAL",
                        "collaboration_id": str(collab.id),
                        "mission_id": str(mission.id),
                    },
                )
            )

        events.append(
            await persist_event(
                self.session,
                event_type="collaboration.requested",
                aggregate_type="collaboration_request",
                aggregate_id=str(collab.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={
                    "collaboration_id": str(collab.id),
                    "mission_id": str(mission.id),
                    "requester_agent_slug": requester.slug,
                    "target_agent_slug": target.slug,
                    "requires_ceo_approval": requires_approval,
                },
            )
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="collaboration.requested",
            target_type="collaboration_request",
            target_id=str(collab.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "mission_id": str(mission.id),
                "requester_agent_slug": requester.slug,
                "target_agent_slug": target.slug,
                "requires_ceo_approval": requires_approval,
            },
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=mission.organization_id,
                agent_id=requester.id,
                mission_id=mission.id,
                event_type="collaboration.requested",
                summary=f"Demande de collaboration vers {target.slug}.",
                details={"collaboration_id": str(collab.id)},
                actor_user_id=actor.id,
            )
        )
        await self.session.commit()
        await self.session.refresh(collab)
        await self._publish(events)
        return (await self._serialize([collab]))[0]

    async def respond(
        self,
        *,
        collaboration_id: uuid.UUID,
        payload: CollaborationRespondRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> CollaborationRequestItem:
        collab = (
            await self.session.execute(
                select(CollaborationRequest)
                .where(CollaborationRequest.id == collaboration_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if collab is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demande de collaboration introuvable.",
            )
        await assert_org_access(self.session, actor, collab.organization_id)
        if collab.status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Collaboration déjà traitée (statut '{collab.status}').",
            )
        if not is_ceo_user(actor):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Seul le CEO peut enregistrer une réponse de collaboration en Phase 5.",
            )
        if payload.decision == "accept" and collab.requires_ceo_approval:
            if collab.approval_status != "APPROVED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Collaboration non autorisée : validation CEO préalable requise "
                        f"(statut actuel : {collab.approval_status})."
                    ),
                )

        requester = (
            await self.session.execute(select(Agent).where(Agent.id == collab.requester_agent_id))
        ).scalar_one()
        target = (
            await self.session.execute(select(Agent).where(Agent.id == collab.target_agent_id))
        ).scalar_one()

        corr_id = correlation_id_ctx.get()
        comm_service = CommunicationService(self.session, self.settings)
        response_message, events = await comm_service.send_message_no_commit(
            payload=MessageCreateRequest(
                mission_id=collab.mission_id,
                sender_agent_slug=target.slug,
                recipient_agent_slug=requester.slug,
                message_type="COLLABORATION_RESPONSE",
                content=payload.reason.strip(),
                structured_payload={
                    "collaboration_id": str(collab.id),
                    "decision": payload.decision,
                },
                correlation_id=corr_id,
            ),
            actor=actor,
        )
        collab.response_message_id = response_message.id
        collab.status = "ACCEPTED" if payload.decision == "accept" else "REJECTED"
        collab.decided_by_user_id = actor.id
        collab.decision_reason = payload.reason.strip()
        collab.responded_at = datetime.now(UTC)

        event_type = (
            "collaboration.accepted"
            if payload.decision == "accept"
            else "collaboration.rejected"
        )
        events.append(
            await persist_event(
                self.session,
                event_type=event_type,
                aggregate_type="collaboration_request",
                aggregate_id=str(collab.id),
                actor_id=str(actor.id),
                correlation_id=corr_id,
                payload={
                    "collaboration_id": str(collab.id),
                    "mission_id": str(collab.mission_id),
                    "status": collab.status,
                    "decision": payload.decision,
                },
            )
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action=f"collaboration.{collab.status.lower()}",
            target_type="collaboration_request",
            target_id=str(collab.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"decision": payload.decision, "reason": payload.reason.strip()},
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=collab.organization_id,
                agent_id=target.id,
                mission_id=collab.mission_id,
                event_type=event_type,
                summary=f"Collaboration {collab.status.lower()} par {target.slug}.",
                details={"collaboration_id": str(collab.id)},
                actor_user_id=actor.id,
            )
        )
        await self.session.commit()
        await self.session.refresh(collab)
        await self._publish(events)
        return (await self._serialize([collab]))[0]

    async def close_collaboration(
        self,
        *,
        collaboration_id: uuid.UUID,
        outcome: str,
        reason: str,
        actor: User,
        ip_address: str | None = None,
    ) -> CollaborationRequestItem:
        """Close an active collaboration as COMPLETED or CANCELLED (CEO-only, audited)."""
        if not is_ceo_user(actor):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Seul le CEO peut clôturer une collaboration.",
            )
        target_status = outcome.upper()
        if target_status not in {"COMPLETED", "CANCELLED"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Statut de clôture invalide (completed ou cancelled attendu).",
            )
        collab = (
            await self.session.execute(
                select(CollaborationRequest)
                .where(CollaborationRequest.id == collaboration_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if collab is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demande de collaboration introuvable.",
            )
        await assert_org_access(self.session, actor, collab.organization_id)
        if target_status == "COMPLETED" and collab.status != "ACCEPTED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Impossible de marquer COMPLETED une collaboration au statut "
                    f"'{collab.status}'."
                ),
            )
        if target_status == "CANCELLED" and collab.status not in {"PENDING", "ACCEPTED"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Impossible d'annuler une collaboration déjà clôturée "
                    f"('{collab.status}')."
                ),
            )

        previous = collab.status
        collab.status = target_status
        collab.decided_by_user_id = actor.id
        collab.decision_reason = reason.strip()
        collab.responded_at = collab.responded_at or datetime.now(UTC)

        corr_id = correlation_id_ctx.get()
        event_type = f"collaboration.{target_status.lower()}"
        event = await persist_event(
            self.session,
            event_type=event_type,
            aggregate_type="collaboration_request",
            aggregate_id=str(collab.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "collaboration_id": str(collab.id),
                "mission_id": str(collab.mission_id),
                "from_status": previous,
                "status": target_status,
            },
        )
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action=event_type,
            target_type="collaboration_request",
            target_id=str(collab.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"from_status": previous, "to_status": target_status, "reason": reason.strip()},
        )
        self.session.add(
            AgentActivityEvent(
                organization_id=collab.organization_id,
                agent_id=collab.requester_agent_id,
                mission_id=collab.mission_id,
                event_type=event_type,
                summary=f"Collaboration {target_status.lower()} par le CEO.",
                details={"collaboration_id": str(collab.id), "reason": reason.strip()},
                actor_user_id=actor.id,
            )
        )
        await self.session.commit()
        await self.session.refresh(collab)
        await self._publish([event])
        return (await self._serialize([collab]))[0]

    async def list_collaborations(
        self,
        *,
        actor: User,
        status_filter: str | None = None,
        mission_id: uuid.UUID | None = None,
        target_agent_id: uuid.UUID | None = None,
        requester_agent_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> CollaborationListResponse:
        org_ids = accessible_organization_ids_subquery(actor)
        stmt = select(CollaborationRequest)
        count_stmt = select(func.count()).select_from(CollaborationRequest)
        filters = []
        if org_ids is not None:
            filters.append(CollaborationRequest.organization_id.in_(org_ids))
        if status_filter:
            if status_filter not in COLLABORATION_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Statut de collaboration invalide.",
                )
            filters.append(CollaborationRequest.status == status_filter)
        if mission_id:
            filters.append(CollaborationRequest.mission_id == mission_id)
        if target_agent_id:
            filters.append(CollaborationRequest.target_agent_id == target_agent_id)
        if requester_agent_id:
            filters.append(CollaborationRequest.requester_agent_id == requester_agent_id)
        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one())
        offset = (page - 1) * page_size
        rows = list(
            (
                await self.session.execute(
                    stmt.order_by(CollaborationRequest.created_at.desc())
                    .offset(offset)
                    .limit(page_size)
                )
            ).scalars().all()
        )
        return CollaborationListResponse(
            items=await self._serialize(rows),
            total=total,
            page=page,
            page_size=page_size,
        )
