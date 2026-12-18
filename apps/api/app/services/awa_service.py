from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.agent import Agent
from app.database.models.conversation import Conversation, ConversationMessage
from app.database.models.mission import Mission
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.orchestration.planner import (
    AwaAnalysisResult,
    ControlledCoordinatorPlanner,
    PlannerPort,
)
from app.modules.orchestration.state_machine import ALL_MISSION_STATUSES
from app.repositories.audit_repository import AuditRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.mission_repository import MissionRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.conversations import (
    ConversationCreateRequest,
    ConversationMessageCreateRequest,
    ConversationMessageItem,
    ConversationReportResponse,
    ConversationSummary,
)
from app.schemas.missions import ConversationDetailResponse, MissionCreateRequest, MissionSummary
from app.services.mission_service import MissionService


class AwaService:
    """Service coordinating CEO <-> Awa conversations, plan dispatch, and factual reports."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings | None = None,
        planner: PlannerPort | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.planner: PlannerPort = planner or ControlledCoordinatorPlanner()
        self.conversations = ConversationRepository(session)
        self.missions = MissionRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.audit = AuditRepository(session)

    async def _get_awa_and_org(self) -> tuple[uuid.UUID, Agent]:
        org = await self.org_repo.get_organization_by_slug("nexora")
        if org is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found."
            )
        awa = (
            await self.session.execute(
                select(Agent).where(Agent.organization_id == org.id, Agent.slug == "awa")
            )
        ).scalar_one_or_none()
        if awa is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Agent Awa introuvable."
            )
        return org.id, awa

    async def _to_summary(self, conv: Conversation) -> ConversationSummary:
        msg_count = await self.conversations.count_messages(conv.id)
        mission_count = await self.conversations.count_missions(conv.id)
        return ConversationSummary(
            id=conv.id,
            title=conv.title,
            status=conv.status,
            context_summary=conv.context_summary,
            message_count=msg_count,
            mission_count=mission_count,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )

    async def list_conversations(self, *, owner: User) -> list[ConversationSummary]:
        rows = await self.conversations.list_by_owner(owner.id)
        return [await self._to_summary(c) for c in rows]

    async def get_conversation_detail(
        self, *, conversation_id: uuid.UUID, owner: User
    ) -> ConversationDetailResponse:
        conv = await self.conversations.get_by_id(conversation_id)
        if conv is None or conv.owner_user_id != owner.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable."
            )

        msgs = await self.conversations.list_messages(conv.id)
        mission_rows = await self.missions.list_missions(
            conv.organization_id, conversation_id=conv.id
        )
        mission_svc = MissionService(self.session, self.settings)
        serialized_missions = await mission_svc.serialize_missions(mission_rows)

        return ConversationDetailResponse(
            conversation=await self._to_summary(conv),
            messages=[ConversationMessageItem.model_validate(m) for m in msgs],
            missions=serialized_missions,
        )

    async def create_conversation(
        self,
        *,
        payload: ConversationCreateRequest,
        owner: User,
        ip_address: str | None = None,
    ) -> ConversationDetailResponse:
        org_id, awa = await self._get_awa_and_org()

        conv = Conversation(
            organization_id=org_id,
            owner_user_id=owner.id,
            agent_id=awa.id,
            title=payload.title.strip(),
            status="active",
            context_summary="",
        )
        self.session.add(conv)
        await self.session.flush()

        await self.audit.record(
            actor_user_id=owner.id,
            actor_type="user",
            action="conversation.created",
            target_type="conversation",
            target_id=str(conv.id),
            status="success",
            correlation_id=correlation_id_ctx.get(),
            ip_address=ip_address,
            details={"title": conv.title},
        )
        await self.session.commit()
        await self.session.refresh(conv)

        if payload.initial_message:
            return await self.send_message(
                conversation_id=conv.id,
                payload=ConversationMessageCreateRequest(content=payload.initial_message),
                owner=owner,
                ip_address=ip_address,
            )

        return await self.get_conversation_detail(conversation_id=conv.id, owner=owner)

    async def send_message(
        self,
        *,
        conversation_id: uuid.UUID,
        payload: ConversationMessageCreateRequest,
        owner: User,
        ip_address: str | None = None,
    ) -> ConversationDetailResponse:
        conv = await self.conversations.get_by_id(conversation_id)
        if conv is None or conv.owner_user_id != owner.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable."
            )

        _, awa = await self._get_awa_and_org()
        prior_messages = await self.conversations.list_messages(conv.id)
        context_snippets = [
            f"{m.sender_type}: {m.content[:240]}" for m in prior_messages[-6:]
        ]
        context_str = "\n".join(context_snippets)

        corr_id = correlation_id_ctx.get()
        ceo_msg = ConversationMessage(
            conversation_id=conv.id,
            sender_type="ceo",
            sender_user_id=owner.id,
            content=payload.content.strip(),
            structured_payload={},
            correlation_id=corr_id,
        )
        self.session.add(ceo_msg)
        await self.session.flush()

        analysis = await self.planner.analyze_request(
            ceo_message=payload.content.strip(),
            conversation_context=context_str,
        )

        awa_msg = ConversationMessage(
            conversation_id=conv.id,
            sender_type="agent",
            sender_agent_id=awa.id,
            content=analysis.summary_reply,
            structured_payload=analysis.model_dump(),
            correlation_id=corr_id,
        )
        self.session.add(awa_msg)

        conv.context_summary = (
            f"Dernière intention : {analysis.detected_intent} | "
            f"Départements : {', '.join(analysis.targeted_departments)}"
        )
        conv.updated_at = datetime.now(UTC)

        ev_msg = await persist_event(
            self.session,
            event_type="conversation.message_created",
            aggregate_type="conversation",
            aggregate_id=str(conv.id),
            actor_id=str(owner.id),
            correlation_id=corr_id,
            payload={
                "conversation_id": str(conv.id),
                "message_id": str(awa_msg.id),
                "planner_mode": analysis.planner_mode,
                "proposed_missions_count": len(analysis.proposed_missions),
            },
        )
        await self.session.commit()

        if self.settings:
            await publish_event_to_redis(ev_msg, self.settings)

        return await self.get_conversation_detail(conversation_id=conv.id, owner=owner)

    async def dispatch_plan(
        self,
        *,
        conversation_id: uuid.UUID,
        message_id: uuid.UUID,
        owner: User,
        ip_address: str | None = None,
    ) -> list[MissionSummary]:
        conv = await self.conversations.get_by_id(conversation_id)
        if conv is None or conv.owner_user_id != owner.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable."
            )

        msg = await self.conversations.get_message_by_id(conv.id, message_id)
        if msg is None or msg.sender_type != "agent":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Proposition structurée d'Awa introuvable.",
            )

        analysis = AwaAnalysisResult.model_validate(msg.structured_payload)
        if analysis.dispatched:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ce plan a déjà été transformé en missions.",
            )

        _, awa = await self._get_awa_and_org()
        prior_msgs = await self.conversations.list_messages(conv.id)
        ceo_source_text = next(
            (m.content for m in reversed(prior_msgs) if m.sender_type == "ceo"),
            conv.title,
        )

        mission_svc = MissionService(self.session, self.settings)
        created_by_ref: dict[int, MissionSummary] = {}
        created_all: list[MissionSummary] = []

        for draft in analysis.proposed_missions:
            dep_ids = [
                created_by_ref[idx].id
                for idx in draft.depends_on_indices
                if idx in created_by_ref
            ]
            created = await mission_svc.create_mission(
                payload=MissionCreateRequest(
                    title=draft.title,
                    description=draft.description,
                    objective=draft.objective,
                    original_ceo_request=ceo_source_text,
                    department_slug=draft.department_slug,
                    assigned_agent_slug=draft.assigned_agent_slug,
                    priority=draft.priority,
                    expected_result=draft.expected_result,
                    expected_deliverables=draft.expected_deliverables,
                    acceptance_criteria=draft.acceptance_criteria,
                    requires_ceo_approval=draft.requires_ceo_approval,
                    conversation_id=conv.id,
                    depends_on_mission_ids=dep_ids,
                ),
                actor=owner,
                ip_address=ip_address,
                delegating_agent=awa,
                source_message_id=msg.id,
            )
            created_by_ref[draft.ref_index] = created
            created_all.append(created)

            for sub in draft.subtasks:
                created_sub = await mission_svc.create_mission(
                    payload=MissionCreateRequest(
                        title=sub.title,
                        description=sub.description,
                        objective=sub.objective,
                        original_ceo_request=ceo_source_text,
                        department_slug=sub.department_slug,
                        assigned_agent_slug=sub.assigned_agent_slug,
                        priority=sub.priority,
                        expected_result=sub.expected_result,
                        expected_deliverables=sub.expected_deliverables,
                        acceptance_criteria=sub.acceptance_criteria,
                        requires_ceo_approval=sub.requires_ceo_approval,
                        parent_mission_id=created.id,
                        conversation_id=conv.id,
                    ),
                    actor=owner,
                    ip_address=ip_address,
                    delegating_agent=awa,
                    source_message_id=msg.id,
                )
                created_all.append(created_sub)

        updated_payload = dict(msg.structured_payload)
        updated_payload["dispatched"] = True
        msg.structured_payload = updated_payload
        await self.session.commit()

        return created_all

    async def generate_conversation_report(
        self, *, conversation_id: uuid.UUID, owner: User
    ) -> ConversationReportResponse:
        conv = await self.conversations.get_by_id(conversation_id)
        if conv is None or conv.owner_user_id != owner.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable."
            )

        rows: list[Mission] = await self.missions.list_missions(
            conv.organization_id, conversation_id=conv.id
        )
        counts = {s: 0 for s in ALL_MISSION_STATUSES}
        awaiting_approval = []
        completed = []
        blocked_failed = []

        for m in rows:
            counts[m.status] = counts.get(m.status, 0) + 1
            if m.status == "awaiting_approval":
                awaiting_approval.append(
                    {
                        "id": str(m.id),
                        "title": m.title,
                        "requires_ceo_approval": m.requires_ceo_approval,
                    }
                )
            elif m.status == "completed":
                completed.append(
                    {
                        "id": str(m.id),
                        "title": m.title,
                        "execution_summary": m.execution_summary,
                        "deliverable_refs": m.deliverable_refs,
                    }
                )
            elif m.status in {"blocked", "failed"}:
                blocked_failed.append(
                    {
                        "id": str(m.id),
                        "title": m.title,
                        "status": m.status,
                        "execution_error": m.execution_error,
                    }
                )

        if not rows:
            summary = "Aucune mission n'a encore été créée à partir de cette conversation."
        else:
            summary = (
                f"Rapport factuel d'Awa sur {len(rows)} mission(s) liée(s) : "
                f"{counts['completed']} terminée(s), {counts['running']} en cours, "
                f"{counts['awaiting_approval']} en attente d'approbation CEO, "
                f"{counts['blocked'] + counts['failed']} bloquée(s)/échouée(s)."
            )

        return ConversationReportResponse(
            conversation_id=conv.id,
            generated_at=datetime.now(UTC),
            total_missions=len(rows),
            counts_by_status=counts,
            awaiting_ceo_approval=awaiting_approval,
            completed_summaries=completed,
            blocked_or_failed=blocked_failed,
            factual_summary=summary,
        )
