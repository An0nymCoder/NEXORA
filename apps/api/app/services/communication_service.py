from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.agent import Agent
from app.database.models.collaboration import AgentActivityEvent, AgentMessage
from app.database.models.mission import Mission
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.phase5.access import (
    accessible_organization_ids_subquery,
    assert_org_access,
    is_ceo_user,
)
from app.modules.phase5.constants import (
    FORBIDDEN_MESSAGE_PAYLOAD_KEYS,
    MESSAGE_STATUSES,
    MESSAGE_TYPES,
)
from app.repositories.audit_repository import AuditRepository
from app.schemas.events import EventEnvelope
from app.schemas.phase5 import (
    AgentMessageItem,
    ConversationListResponse,
    ConversationSummary,
    MessageCreateRequest,
    MessageListResponse,
    MessageReadResponse,
)


def _find_forbidden_key(payload: Any, path: str = "") -> str | None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            normalized = str(key).strip().lower()
            current = f"{path}.{key}" if path else str(key)
            if normalized in FORBIDDEN_MESSAGE_PAYLOAD_KEYS:
                return current
            nested = _find_forbidden_key(value, current)
            if nested:
                return nested
    elif isinstance(payload, list):
        for index, item in enumerate(payload):
            nested = _find_forbidden_key(item, f"{path}[{index}]")
            if nested:
                return nested
    return None


class CommunicationService:
    """Structured PostgreSQL-backed inter-agent communication with RBAC and org isolation."""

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
        return agent

    async def _serialize_messages(
        self, rows: list[AgentMessage]
    ) -> list[AgentMessageItem]:
        if not rows:
            return []
        agent_ids = {
            agent_id
            for row in rows
            for agent_id in (row.sender_agent_id, row.recipient_agent_id)
            if agent_id is not None
        }
        agents: dict[uuid.UUID, Agent] = {}
        if agent_ids:
            result = (
                await self.session.execute(select(Agent).where(Agent.id.in_(agent_ids)))
            ).scalars().all()
            agents = {a.id: a for a in result}
        items: list[AgentMessageItem] = []
        for row in rows:
            sender_agent = agents.get(row.sender_agent_id) if row.sender_agent_id else None
            recipient_agent = (
                agents.get(row.recipient_agent_id) if row.recipient_agent_id else None
            )
            items.append(
                AgentMessageItem(
                    id=row.id,
                    organization_id=row.organization_id,
                    mission_id=row.mission_id,
                    subtask_id=row.subtask_id,
                    sender_agent_id=row.sender_agent_id,
                    sender_agent_slug=sender_agent.slug if sender_agent else None,
                    sender_user_id=row.sender_user_id,
                    recipient_agent_id=row.recipient_agent_id,
                    recipient_agent_slug=recipient_agent.slug if recipient_agent else None,
                    recipient_user_id=row.recipient_user_id,
                    message_type=row.message_type,
                    content=row.content,
                    structured_payload=dict(row.structured_payload or {}),
                    status=row.status,
                    thread_key=row.thread_key,
                    correlation_id=row.correlation_id,
                    reply_to_message_id=row.reply_to_message_id,
                    read_at=row.read_at,
                    idempotency_key=row.idempotency_key,
                    created_at=row.created_at,
                )
            )
        return items

    async def serialize_one(self, row: AgentMessage) -> AgentMessageItem:
        return (await self._serialize_messages([row]))[0]

    def _is_global_reader(self, actor: User) -> bool:
        return is_ceo_user(actor)

    async def _prepare_message(
        self, payload: MessageCreateRequest, actor: User
    ) -> tuple[AgentMessage, list[EventEnvelope]]:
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
        corr_id = payload.correlation_id or correlation_id_ctx.get()

        if payload.message_type not in MESSAGE_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Type de message invalide.",
            )
        forbidden = _find_forbidden_key(payload.structured_payload or {})
        if forbidden:
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="communication.message.denied",
                target_type="mission",
                target_id=str(mission.id),
                status="denied",
                correlation_id=corr_id,
                details={"reason": "forbidden_payload_key", "key": forbidden},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Message refusé : le contenu structuré ne peut pas transporter de "
                    f"permission ou d'opération interdite ('{forbidden}')."
                ),
            )

        if payload.subtask_id is not None:
            subtask = (
                await self.session.execute(
                    select(Mission).where(Mission.id == payload.subtask_id)
                )
            ).scalar_one_or_none()
            if subtask is None or subtask.organization_id != mission.organization_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Sous-tâche introuvable."
                )

        if payload.reply_to_message_id is not None:
            parent_msg = (
                await self.session.execute(
                    select(AgentMessage).where(AgentMessage.id == payload.reply_to_message_id)
                )
            ).scalar_one_or_none()
            if parent_msg is None or parent_msg.organization_id != mission.organization_id:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Message parent introuvable.",
                )

        if payload.idempotency_key:
            existing = (
                await self.session.execute(
                    select(AgentMessage).where(
                        AgentMessage.organization_id == mission.organization_id,
                        AgentMessage.idempotency_key == payload.idempotency_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return existing, []

        sender_agent: Agent | None = None
        sender_user_id: uuid.UUID | None = None
        if payload.sender_agent_slug:
            if not self._is_global_reader(actor):
                await self.audit.record(
                    actor_user_id=actor.id,
                    actor_type="user",
                    action="communication.message.denied",
                    target_type="mission",
                    target_id=str(mission.id),
                    status="denied",
                    correlation_id=corr_id,
                    details={"reason": "agent_impersonation", "sender": payload.sender_agent_slug},
                )
                await self.session.commit()
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Un utilisateur non CEO ne peut pas écrire au nom d'un agent.",
                )
            sender_agent = await self._resolve_agent(
                mission.organization_id, payload.sender_agent_slug
            )
            if not (sender_agent.phase == 1 and sender_agent.is_enabled and sender_agent.is_lead):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Émetteur agent non autorisé (responsable Phase 1 requis).",
                )
        else:
            sender_user_id = actor.id

        recipient_agent: Agent | None = None
        if payload.recipient_agent_slug:
            recipient_agent = await self._resolve_agent(
                mission.organization_id, payload.recipient_agent_slug
            )
            if not (
                recipient_agent.phase == 1
                and recipient_agent.is_enabled
                and recipient_agent.is_lead
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Destinataire agent non autorisé (responsable Phase 1 activé requis).",
                )
            if sender_agent is not None and recipient_agent.id == sender_agent.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Un agent ne peut pas s'envoyer un message à lui-même.",
                )

        recipient_user_id = payload.recipient_user_id
        if recipient_user_id is not None and recipient_user_id != actor.id:
            if not self._is_global_reader(actor):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Destinataire utilisateur non autorisé.",
                )

        if recipient_agent is not None and sender_agent is not None:
            participants = sorted([sender_agent.slug, recipient_agent.slug])
            thread_key = f"direct:{participants[0]}:{participants[1]}"
        elif recipient_agent is not None:
            thread_key = f"direct:user:{actor.id}:agent:{recipient_agent.slug}"
        elif sender_agent is not None:
            thread_key = f"mission:{mission.id}:agent:{sender_agent.slug}"
        else:
            thread_key = f"mission:{mission.id}"

        message = AgentMessage(
            organization_id=mission.organization_id,
            mission_id=mission.id,
            subtask_id=payload.subtask_id,
            sender_agent_id=sender_agent.id if sender_agent else None,
            sender_user_id=sender_user_id,
            recipient_agent_id=recipient_agent.id if recipient_agent else None,
            recipient_user_id=recipient_user_id,
            message_type=payload.message_type,
            content=payload.content.strip(),
            structured_payload=dict(payload.structured_payload or {}),
            status="SENT",
            thread_key=thread_key,
            correlation_id=corr_id,
            reply_to_message_id=payload.reply_to_message_id,
            idempotency_key=payload.idempotency_key,
        )
        self.session.add(message)
        await self.session.flush()

        sender_label = sender_agent.slug if sender_agent else f"user:{actor.id}"
        recipient_label = (
            recipient_agent.slug
            if recipient_agent
            else (f"user:{recipient_user_id}" if recipient_user_id else "mission")
        )
        event = await persist_event(
            self.session,
            event_type="agent.message.created",
            aggregate_type="agent_message",
            aggregate_id=str(message.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "message_id": str(message.id),
                "mission_id": str(mission.id),
                "message_type": message.message_type,
                "sender": sender_label,
                "recipient": recipient_label,
                "thread_key": thread_key,
            },
        )
        if sender_agent is not None:
            self.session.add(
                AgentActivityEvent(
                    organization_id=mission.organization_id,
                    agent_id=sender_agent.id,
                    mission_id=mission.id,
                    event_type="message.sent",
                    summary=f"Message {message.message_type} envoyé à {recipient_label}.",
                    details={"message_id": str(message.id)},
                    actor_user_id=actor.id,
                )
            )
        if recipient_agent is not None:
            self.session.add(
                AgentActivityEvent(
                    organization_id=mission.organization_id,
                    agent_id=recipient_agent.id,
                    mission_id=mission.id,
                    event_type="message.received",
                    summary=f"Message {message.message_type} reçu de {sender_label}.",
                    details={"message_id": str(message.id)},
                    actor_user_id=actor.id,
                )
            )
        return message, [event]

    async def send_message(
        self,
        *,
        payload: MessageCreateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> AgentMessageItem:
        message, events = await self._prepare_message(payload, actor)
        if not events and message.id is not None:
            # Idempotent replay: existing message returned without duplicate event.
            return await self.serialize_one(message)
        corr_id = correlation_id_ctx.get()
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="communication.message.sent",
            target_type="agent_message",
            target_id=str(message.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "mission_id": str(message.mission_id),
                "message_type": message.message_type,
                "thread_key": message.thread_key,
            },
        )
        await self.session.commit()
        await self.session.refresh(message)
        await self._publish(events)
        return await self.serialize_one(message)

    async def send_message_no_commit(
        self, *, payload: MessageCreateRequest, actor: User
    ) -> tuple[AgentMessage, list[EventEnvelope]]:
        return await self._prepare_message(payload, actor)

    async def _accessible_query(self, actor: User):
        stmt = select(AgentMessage)
        org_ids = accessible_organization_ids_subquery(actor)
        if org_ids is not None:
            stmt = stmt.where(AgentMessage.organization_id.in_(org_ids))
        if not self._is_global_reader(actor):
            stmt = stmt.where(
                (AgentMessage.sender_user_id == actor.id)
                | (AgentMessage.recipient_user_id == actor.id)
            )
        return stmt

    async def list_messages(
        self,
        *,
        actor: User,
        mission_id: uuid.UUID | None = None,
        message_type: str | None = None,
        thread_key: str | None = None,
        sender_agent_id: uuid.UUID | None = None,
        recipient_agent_id: uuid.UUID | None = None,
        unread_only: bool = False,
        status_filter: str | None = None,
        page: int = 1,
        page_size: int = 25,
    ) -> MessageListResponse:
        base = await self._accessible_query(actor)
        count_stmt = select(func.count()).select_from(AgentMessage)
        org_ids = accessible_organization_ids_subquery(actor)
        if org_ids is not None:
            count_stmt = count_stmt.where(AgentMessage.organization_id.in_(org_ids))
        if not self._is_global_reader(actor):
            participant = (AgentMessage.sender_user_id == actor.id) | (
                AgentMessage.recipient_user_id == actor.id
            )
            count_stmt = count_stmt.where(participant)
        filters = []
        if mission_id:
            filters.append(AgentMessage.mission_id == mission_id)
        if message_type:
            if message_type not in MESSAGE_TYPES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Type de message invalide.",
                )
            filters.append(AgentMessage.message_type == message_type)
        if thread_key:
            filters.append(AgentMessage.thread_key == thread_key)
        if sender_agent_id:
            filters.append(AgentMessage.sender_agent_id == sender_agent_id)
        if recipient_agent_id:
            filters.append(AgentMessage.recipient_agent_id == recipient_agent_id)
        if unread_only:
            filters.append(AgentMessage.status == "SENT")
        if status_filter:
            if status_filter not in MESSAGE_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Statut de message invalide.",
                )
            filters.append(AgentMessage.status == status_filter)

        if filters:
            base = base.where(*filters)
            count_stmt = count_stmt.where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one())
        offset = (page - 1) * page_size
        rows = list(
            (
                await self.session.execute(
                    base.order_by(AgentMessage.created_at.desc())
                    .offset(offset)
                    .limit(page_size)
                )
            ).scalars().all()
        )
        unread_stmt = select(func.count()).select_from(AgentMessage).where(
            AgentMessage.status == "SENT"
        )
        if org_ids is not None:
            unread_stmt = unread_stmt.where(AgentMessage.organization_id.in_(org_ids))
        if not self._is_global_reader(actor):
            unread_stmt = unread_stmt.where(
                (AgentMessage.sender_user_id == actor.id)
                | (AgentMessage.recipient_user_id == actor.id)
            )
        unread_count = int((await self.session.execute(unread_stmt)).scalar_one())
        return MessageListResponse(
            items=await self._serialize_messages(rows),
            total=total,
            page=page,
            page_size=page_size,
            unread_count=unread_count,
        )

    async def mark_read(
        self, *, message_id: uuid.UUID, actor: User
    ) -> MessageReadResponse:
        message = (
            await self.session.execute(
                select(AgentMessage)
                .where(AgentMessage.id == message_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Message introuvable."
            )
        await assert_org_access(self.session, actor, message.organization_id)
        if not self._is_global_reader(actor):
            if actor.id not in {message.sender_user_id, message.recipient_user_id}:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Accès refusé : ce message ne vous est pas adressé.",
                )
        marked = False
        if message.status == "SENT":
            message.status = "READ"
            message.read_at = datetime.now(UTC)
            marked = True
            await self.session.commit()
        return MessageReadResponse(
            message=await self.serialize_one(message), marked_read=marked
        )

    async def archive_message(
        self, *, message_id: uuid.UUID, actor: User
    ) -> AgentMessageItem:
        message = (
            await self.session.execute(
                select(AgentMessage)
                .where(AgentMessage.id == message_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Message introuvable."
            )
        await assert_org_access(self.session, actor, message.organization_id)
        if not self._is_global_reader(actor):
            if actor.id not in {message.sender_user_id, message.recipient_user_id}:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Accès refusé : ce message ne vous est pas adressé.",
                )
        if message.status != "ARCHIVED":
            message.status = "ARCHIVED"
            message.read_at = message.read_at or datetime.now(UTC)
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="communication.message.archived",
                target_type="agent_message",
                target_id=str(message.id),
                status="success",
                correlation_id=correlation_id_ctx.get(),
                details={"mission_id": str(message.mission_id)},
            )
            await self.session.commit()
            await self.session.refresh(message)
        return await self.serialize_one(message)

    async def list_conversations(
        self, *, actor: User, page: int = 1, page_size: int = 25
    ) -> ConversationListResponse:
        stmt = await self._accessible_query(actor)
        rows = list(
            (
                await self.session.execute(
                    stmt.order_by(AgentMessage.created_at.desc()).limit(1000)
                )
            ).scalars().all()
        )
        grouped: dict[str, list[AgentMessage]] = {}
        for row in rows:
            grouped.setdefault(row.thread_key, []).append(row)
        ordered = sorted(
            grouped.items(), key=lambda kv: kv[1][0].created_at, reverse=True
        )
        total = len(ordered)
        offset = (page - 1) * page_size
        page_items = ordered[offset : offset + page_size]
        summaries: list[ConversationSummary] = []
        for thread_key, messages in page_items:
            serialized_last = (await self._serialize_messages([messages[0]]))[0]
            summaries.append(
                ConversationSummary(
                    thread_key=thread_key,
                    mission_id=messages[0].mission_id,
                    message_count=len(messages),
                    last_message_at=messages[0].created_at,
                    unread_count=sum(1 for m in messages if m.status == "SENT"),
                    last_message=serialized_last,
                )
            )
        return ConversationListResponse(items=summaries, total=total)
