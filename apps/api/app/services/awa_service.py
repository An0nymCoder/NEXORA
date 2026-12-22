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
from app.modules.orchestration.awa_planner import _validate_plan_dag, topological_order_drafts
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
from app.schemas.events import EventEnvelope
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
        org_id, _ = await self._get_awa_and_org()
        rows = await self.conversations.list_by_owner(owner.id)
        return [await self._to_summary(c) for c in rows if c.organization_id == org_id]

    async def get_conversation_detail(
        self, *, conversation_id: uuid.UUID, owner: User
    ) -> ConversationDetailResponse:
        org_id, _ = await self._get_awa_and_org()
        conv = await self.conversations.get_by_id(conversation_id)
        if conv is None or conv.organization_id != org_id or conv.owner_user_id != owner.id:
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
        org_id, awa = await self._get_awa_and_org()
        conv = (
            await self.session.execute(
                select(Conversation)
                .where(
                    Conversation.id == conversation_id,
                    Conversation.organization_id == org_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if conv is None or conv.owner_user_id != owner.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable."
            )

        prior_messages = await self.conversations.list_messages(conv.id)
        if self.settings is not None:
            max_msgs = self.settings.AI_MAX_CONVERSATION_TURNS * 2
            if len(prior_messages) >= max_msgs:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Limite de {self.settings.AI_MAX_CONVERSATION_TURNS} tours atteinte pour "
                        "cette conversation ; ouvrez une nouvelle conversation."
                    ),
                )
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
            structured_payload=analysis.model_dump(mode="json"),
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
        corr_id = correlation_id_ctx.get()
        if owner.role.lower() != "ceo" and not bool(owner.is_superuser):
            await self.audit.record(
                actor_user_id=owner.id,
                actor_type="user",
                action="awa.legacy_plan.dispatch_denied",
                target_type="conversation_message",
                target_id=str(message_id),
                status="denied",
                correlation_id=corr_id,
                ip_address=ip_address,
                details={"actor_role": owner.role},
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Seul le Founder & CEO est autorisé à dispatcher un plan en missions.",
            )

        org_id, awa = await self._get_awa_and_org()
        conv = await self.conversations.get_by_id(conversation_id)
        if conv is None or conv.organization_id != org_id or conv.owner_user_id != owner.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable."
            )

        msg = (
            await self.session.execute(
                select(ConversationMessage)
                .where(
                    ConversationMessage.id == message_id,
                    ConversationMessage.conversation_id == conv.id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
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
        if not analysis.proposed_missions:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cette proposition ne contient aucune mission exploitable.",
            )

        try:
            _validate_plan_dag(analysis.proposed_missions)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Graphe de dépendances incohérent : {exc}",
            ) from exc

        prior_msgs = await self.conversations.list_messages(conv.id)
        ceo_source_text = next(
            (m.content for m in reversed(prior_msgs) if m.sender_type == "ceo"),
            conv.title,
        )

        mission_svc = MissionService(self.session, self.settings)
        created_by_ref: dict[int, MissionSummary] = {}
        created_all: list[MissionSummary] = []
        pending_events: list[EventEnvelope] = []
        approval_now = datetime.now(UTC)

        ordered_missions = topological_order_drafts(analysis.proposed_missions, validate=False)
        for draft in ordered_missions:
            dep_ids = [created_by_ref[idx].id for idx in draft.depends_on_indices]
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
                    approval_reason=draft.approval_reason,
                    constraints=list(draft.constraints),
                    complexity=draft.complexity,
                    estimated_effort=draft.estimated_effort,
                    required_competencies=list(draft.required_competencies),
                    conversation_id=conv.id,
                    depends_on_mission_ids=dep_ids,
                ),
                actor=owner,
                ip_address=ip_address,
                delegating_agent=awa,
                source_message_id=msg.id,
                approved_by_user_id=owner.id,
                approved_at=approval_now,
                commit=False,
                out_events=pending_events,
            )
            created_by_ref[draft.ref_index] = created
            created_all.append(created)

        for draft in ordered_missions:
            created = created_by_ref[draft.ref_index]
            sub_by_ref: dict[int, MissionSummary] = {}
            for sub in topological_order_drafts(draft.subtasks, validate=False):
                sub_dep_ids = [sub_by_ref[idx].id for idx in sub.depends_on_indices]
                sub_dep_ids.extend(
                    created_by_ref[idx].id for idx in sub.depends_on_mission_indices
                )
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
                        approval_reason=sub.approval_reason,
                        constraints=list(sub.constraints),
                        complexity=sub.complexity,
                        estimated_effort=sub.estimated_effort,
                        required_competencies=list(sub.required_competencies),
                        parent_mission_id=created.id,
                        conversation_id=conv.id,
                        depends_on_mission_ids=sub_dep_ids,
                    ),
                    actor=owner,
                    ip_address=ip_address,
                    delegating_agent=awa,
                    source_message_id=msg.id,
                    approved_by_user_id=owner.id,
                    approved_at=approval_now,
                    commit=False,
                    out_events=pending_events,
                )
                sub_by_ref[sub.ref_index] = created_sub
                created_all.append(created_sub)

        updated_payload = dict(msg.structured_payload)
        updated_payload["dispatched"] = True
        updated_payload["auto_execution_enabled"] = False
        msg.structured_payload = updated_payload

        await self.audit.record(
            actor_user_id=owner.id,
            actor_type="user",
            action="awa.legacy_plan.dispatched",
            target_type="conversation_message",
            target_id=str(msg.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "conversation_id": str(conv.id),
                "created_missions": len(created_all),
                "auto_execution_triggered": False,
            },
        )
        ev_disp = await persist_event(
            self.session,
            event_type="awa.plan_dispatched",
            aggregate_type="conversation",
            aggregate_id=str(conv.id),
            actor_id=str(owner.id),
            correlation_id=corr_id,
            payload={
                "conversation_id": str(conv.id),
                "message_id": str(msg.id),
                "created_missions": len(created_all),
            },
        )
        pending_events.append(ev_disp)
        await self.session.commit()

        if self.settings:
            for ev in pending_events:
                await publish_event_to_redis(ev, self.settings)

        return created_all

    async def generate_conversation_report(
        self, *, conversation_id: uuid.UUID, owner: User
    ) -> ConversationReportResponse:
        org_id, _ = await self._get_awa_and_org()
        conv = await self.conversations.get_by_id(conversation_id)
        if conv is None or conv.organization_id != org_id or conv.owner_user_id != owner.id:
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
