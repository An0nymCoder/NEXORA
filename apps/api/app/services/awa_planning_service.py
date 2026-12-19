from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx
from app.database.models.agent import Agent
from app.database.models.plan_draft import AwaPlanDraft
from app.database.models.skill import Skill
from app.database.models.user import User
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.orchestration.awa_planner import AwaIntelligentPlanner
from app.modules.orchestration.planner import (
    ApprovedSkillCandidate,
    AwaAnalysisResult,
    PlannerPort,
)
from app.repositories.audit_repository import AuditRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.plan_draft_repository import PlanDraftRepository
from app.repositories.skill_repository import SkillRepository
from app.schemas.awa import (
    AwaAnalyzeRequest,
    AwaDraftApproveResponse,
    AwaDraftDecisionRequest,
    AwaDraftListResponse,
    AwaPlanDraftDetail,
)
from app.schemas.events import EventEnvelope
from app.schemas.missions import MissionCreateRequest, MissionSummary
from app.services.mission_service import MissionService
from app.services.skill_service import SkillService

_DOMAIN_DEPARTMENT_MAP: dict[str, list[str]] = {
    "development": ["development"],
    "audiovisual": ["audiovisual"],
    "social-media": ["social-media"],
    "opportunities": ["opportunities"],
    "transverse": ["management", "development", "audiovisual", "social-media", "opportunities"],
}


class AwaPlanningService:
    """Service orchestrating Awa's real request analysis, draft persistence, and CEO approval."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        planner: PlannerPort | None = None,
        runtime_planner: PlannerPort | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.planner: PlannerPort = planner or AwaIntelligentPlanner()
        self.runtime_planner: PlannerPort | None = runtime_planner
        self.drafts = PlanDraftRepository(session)
        self.skills = SkillRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.audit = AuditRepository(session)

    async def _require_org_and_awa(self) -> tuple[uuid.UUID, Agent]:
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

    async def _load_verified_approved_skills(
        self, org_id: uuid.UUID
    ) -> list[ApprovedSkillCandidate]:
        rows: list[Skill] = await self.skills.list_skills(
            organization_id=org_id, status="APPROVED", limit=500
        )
        candidates: list[ApprovedSkillCandidate] = []
        for sk in rows:
            if sk.status != "APPROVED" or sk.source_modified_detected:
                continue
            candidates.append(
                ApprovedSkillCandidate(
                    skill_id=sk.id,
                    slug=sk.slug,
                    name=sk.name,
                    description=sk.description,
                    domain=sk.domain,
                    category=sk.category,
                    tags=list(sk.tags or []),
                    compatible_departments=_DOMAIN_DEPARTMENT_MAP.get(sk.domain, ["management"]),
                    score_total=sk.score_total,
                    sha256_digest=sk.sha256_digest,
                    status=sk.status,
                    source_modified_detected=sk.source_modified_detected,
                )
            )
        return candidates

    def _serialize_draft(self, draft: AwaPlanDraft) -> AwaPlanDraftDetail:
        analysis = AwaAnalysisResult.model_validate(draft.analysis_payload)
        return AwaPlanDraftDetail(
            id=draft.id,
            organization_id=draft.organization_id,
            conversation_id=draft.conversation_id,
            source_message_id=draft.source_message_id,
            created_by_user_id=draft.created_by_user_id,
            reviewed_by_user_id=draft.reviewed_by_user_id,
            title=draft.title,
            ceo_request=draft.ceo_request,
            conversation_context=draft.conversation_context,
            status=draft.status,
            request_assessment=draft.request_assessment,
            planner_mode=draft.planner_mode,
            ai_gateway_connected=draft.ai_gateway_connected,
            runtime_used=draft.runtime_used,
            tool_permission_policy=draft.tool_permission_policy,
            auto_execution_enabled=draft.auto_execution_enabled,
            confidence_score=draft.confidence_score,
            overall_complexity=draft.overall_complexity,
            targeted_departments=list(draft.targeted_departments or []),
            objectives=list(draft.objectives or []),
            constraints=list(draft.constraints or []),
            deliverables=list(draft.deliverables or []),
            missing_information=list(draft.missing_information or []),
            clarification_questions=list(draft.clarification_questions or []),
            sensitive_actions_detected=list(draft.sensitive_actions_detected or []),
            required_competencies=list(draft.required_competencies or []),
            selected_approved_skills=list(draft.selected_approved_skills or []),
            skill_gaps=list(draft.skill_gaps or []),
            created_mission_ids=list(draft.created_mission_ids or []),
            review_reason=draft.review_reason,
            reviewed_at=draft.reviewed_at,
            created_at=draft.created_at,
            updated_at=draft.updated_at,
            analysis=analysis,
        )

    async def analyze_and_create_draft(
        self,
        *,
        payload: AwaAnalyzeRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> AwaPlanDraftDetail:
        org_id, _awa = await self._require_org_and_awa()

        chosen_planner = self.planner
        if payload.use_runtime:
            if self.runtime_planner is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Planification via Antigravity Runtime indisponible "
                        "(runtime non injecté ou désactivé)."
                    ),
                )
            chosen_planner = self.runtime_planner

        approved_skills = await self._load_verified_approved_skills(org_id)
        analysis = await chosen_planner.analyze_request(
            ceo_message=payload.ceo_request,
            conversation_context=payload.conversation_context,
            approved_skills=approved_skills,
        )
        # Strict governance override: planning never triggers automatic execution
        analysis = analysis.model_copy(
            update={
                "tool_permission_policy": "strict",
                "auto_execution_enabled": False,
                "dispatched": False,
            }
        )

        # Defense-in-depth: keep only skill IDs present in our verified APPROVED pool
        verified_ids = {s.skill_id for s in approved_skills}
        valid_skill_dicts = [
            ref.model_dump(mode="json")
            for ref in analysis.selected_approved_skills
            if ref.skill_id in verified_ids
        ]

        draft_title = (
            payload.title.strip()
            if payload.title and payload.title.strip()
            else payload.ceo_request.strip()[:110]
        )
        draft_status = (
            "PENDING_CEO_APPROVAL"
            if analysis.request_assessment == "valid"
            else "NEEDS_CLARIFICATION"
        )

        corr_id = correlation_id_ctx.get()
        draft = AwaPlanDraft(
            organization_id=org_id,
            conversation_id=payload.conversation_id,
            created_by_user_id=actor.id,
            title=draft_title,
            ceo_request=payload.ceo_request.strip(),
            conversation_context=payload.conversation_context.strip(),
            status=draft_status,
            request_assessment=analysis.request_assessment,
            planner_mode=analysis.planner_mode,
            ai_gateway_connected=analysis.ai_gateway_connected,
            runtime_used=analysis.runtime_used,
            tool_permission_policy="strict",
            auto_execution_enabled=False,
            confidence_score=analysis.confidence_score,
            overall_complexity=analysis.overall_complexity,
            targeted_departments=list(analysis.targeted_departments),
            objectives=list(analysis.objectives),
            constraints=list(analysis.constraints),
            deliverables=list(analysis.deliverables),
            missing_information=list(analysis.missing_information),
            clarification_questions=list(analysis.clarification_questions),
            sensitive_actions_detected=list(analysis.sensitive_actions_detected),
            required_competencies=list(analysis.required_competencies),
            selected_approved_skills=valid_skill_dicts,
            skill_gaps=list(analysis.skill_gaps),
            analysis_payload=analysis.model_dump(mode="json"),
            created_mission_ids=[],
        )
        self.session.add(draft)
        await self.session.flush()

        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="awa.plan.analyzed",
            target_type="awa_plan_draft",
            target_id=str(draft.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "request_assessment": draft.request_assessment,
                "draft_status": draft.status,
                "planner_mode": draft.planner_mode,
                "targeted_departments": draft.targeted_departments,
                "proposed_missions": len(analysis.proposed_missions),
                "selected_approved_skills": len(valid_skill_dicts),
                "auto_execution_enabled": False,
            },
        )
        ev = await persist_event(
            self.session,
            event_type="awa.plan_created",
            aggregate_type="awa_plan_draft",
            aggregate_id=str(draft.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "draft_id": str(draft.id),
                "status": draft.status,
                "request_assessment": draft.request_assessment,
                "proposed_missions": len(analysis.proposed_missions),
            },
        )
        await self.session.commit()
        await self.session.refresh(draft)
        await publish_event_to_redis(ev, self.settings)
        return self._serialize_draft(draft)

    async def list_drafts(
        self, *, status_filter: str | None = None
    ) -> AwaDraftListResponse:
        org_id, _ = await self._require_org_and_awa()
        rows = await self.drafts.list_drafts(
            organization_id=org_id, status=status_filter
        )
        counts = await self.drafts.count_by_status(org_id)
        return AwaDraftListResponse(
            items=[self._serialize_draft(d) for d in rows],
            total=len(rows),
            counts_by_status=counts,
        )

    async def get_draft(self, *, draft_id: uuid.UUID) -> AwaPlanDraftDetail:
        org_id, _ = await self._require_org_and_awa()
        draft = await self.drafts.get_by_id(draft_id)
        if draft is None or draft.organization_id != org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Brouillon Awa introuvable."
            )
        return self._serialize_draft(draft)

    def _require_ceo_actor(self, actor: User, action_name: str) -> None:
        if actor.role.lower() != "ceo":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Seul le Founder & CEO est autorisé à {action_name}.",
            )

    async def approve_draft(
        self,
        *,
        draft_id: uuid.UUID,
        payload: AwaDraftDecisionRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> AwaDraftApproveResponse:
        if actor.role.lower() != "ceo":
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="awa.draft.approve_denied",
                target_type="awa_plan_draft",
                target_id=str(draft_id),
                status="denied",
                correlation_id=correlation_id_ctx.get(),
                ip_address=ip_address,
                details={"actor_role": actor.role},
            )
            await self.session.commit()
            self._require_ceo_actor(actor, "approuver un brouillon de mission")

        org_id, awa = await self._require_org_and_awa()
        draft = await self.drafts.get_by_id(draft_id)
        if draft is None or draft.organization_id != org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Brouillon Awa introuvable."
            )

        if draft.status != "PENDING_CEO_APPROVAL":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Impossible d'approuver un brouillon au statut '{draft.status}' "
                    "(statut PENDING_CEO_APPROVAL requis)."
                ),
            )

        analysis = AwaAnalysisResult.model_validate(draft.analysis_payload)
        if not analysis.proposed_missions:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Ce brouillon ne contient aucune mission exploitable.",
            )

        # Re-verify every selected skill is still APPROVED & unmodified in PostgreSQL
        mission_svc = MissionService(self.session, self.settings)
        skill_svc = SkillService(session=self.session, settings=self.settings)

        all_referenced_skills = {
            s.skill_id: s
            for s in [
                *analysis.selected_approved_skills,
                *(s for m in analysis.proposed_missions for s in m.selected_skills),
            ]
        }
        for skill_ref in all_referenced_skills.values():
            sk = await self.skills.get_by_id(skill_ref.skill_id)
            if (
                sk is None
                or sk.organization_id != org_id
                or sk.status != "APPROVED"
                or sk.source_modified_detected
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Le skill '{skill_ref.slug}' n'est plus APPROVED ou intègre : "
                        "approbation du brouillon bloquée par gouvernance."
                    ),
                )

        created_by_ref: dict[int, MissionSummary] = {}
        created_all: list[MissionSummary] = []
        projected_count = 0

        for m_draft in analysis.proposed_missions:
            dep_ids = [
                created_by_ref[idx].id
                for idx in m_draft.depends_on_indices
                if idx in created_by_ref
            ]
            created = await mission_svc.create_mission(
                payload=MissionCreateRequest(
                    title=m_draft.title,
                    description=m_draft.description,
                    objective=m_draft.objective,
                    original_ceo_request=draft.ceo_request,
                    department_slug=m_draft.department_slug,
                    assigned_agent_slug=m_draft.assigned_agent_slug,
                    priority=m_draft.priority,
                    expected_result=m_draft.expected_result,
                    expected_deliverables=m_draft.expected_deliverables,
                    acceptance_criteria=m_draft.acceptance_criteria,
                    requires_ceo_approval=m_draft.requires_ceo_approval,
                    conversation_id=draft.conversation_id,
                    depends_on_mission_ids=dep_ids,
                ),
                actor=actor,
                ip_address=ip_address,
                delegating_agent=awa,
                source_message_id=draft.source_message_id,
            )
            created_by_ref[m_draft.ref_index] = created
            created_all.append(created)

            if payload.project_skills_to_workspaces and m_draft.selected_skills:
                skill_ids = [s.skill_id for s in m_draft.selected_skills]
                projected = await skill_svc.distribute_to_mission(
                    mission_id=created.id,
                    skill_ids=skill_ids,
                    rationale=f"Validation CEO du brouillon Awa '{draft.title}'",
                    actor=actor,
                )
                projected_count += len(projected)

            for sub in m_draft.subtasks:
                created_sub = await mission_svc.create_mission(
                    payload=MissionCreateRequest(
                        title=sub.title,
                        description=sub.description,
                        objective=sub.objective,
                        original_ceo_request=draft.ceo_request,
                        department_slug=sub.department_slug,
                        assigned_agent_slug=sub.assigned_agent_slug,
                        priority=sub.priority,
                        expected_result=sub.expected_result,
                        expected_deliverables=sub.expected_deliverables,
                        acceptance_criteria=sub.acceptance_criteria,
                        requires_ceo_approval=sub.requires_ceo_approval,
                        parent_mission_id=created.id,
                        conversation_id=draft.conversation_id,
                    ),
                    actor=actor,
                    ip_address=ip_address,
                    delegating_agent=awa,
                    source_message_id=draft.source_message_id,
                )
                created_all.append(created_sub)

        updated_analysis = dict(draft.analysis_payload)
        updated_analysis["dispatched"] = True
        updated_analysis["auto_execution_enabled"] = False
        draft.analysis_payload = updated_analysis
        draft.status = "APPROVED"
        draft.reviewed_by_user_id = actor.id
        draft.reviewed_at = datetime.now(UTC)
        draft.review_reason = payload.reason.strip()
        draft.created_mission_ids = [str(m.id) for m in created_all]

        corr_id = correlation_id_ctx.get()
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="awa.draft.approved",
            target_type="awa_plan_draft",
            target_id=str(draft.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "created_missions": len(created_all),
                "projected_skills_count": projected_count,
                "reason": draft.review_reason,
                "auto_execution_triggered": False,
            },
        )
        ev: EventEnvelope = await persist_event(
            self.session,
            event_type="awa.draft_approved",
            aggregate_type="awa_plan_draft",
            aggregate_id=str(draft.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "draft_id": str(draft.id),
                "created_missions": len(created_all),
                "projected_skills_count": projected_count,
            },
        )
        await self.session.commit()
        await self.session.refresh(draft)
        await publish_event_to_redis(ev, self.settings)

        return AwaDraftApproveResponse(
            draft=self._serialize_draft(draft),
            created_missions=created_all,
            projected_skills_count=projected_count,
            auto_execution_triggered=False,
        )

    async def reject_draft(
        self,
        *,
        draft_id: uuid.UUID,
        payload: AwaDraftDecisionRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> AwaPlanDraftDetail:
        if actor.role.lower() != "ceo":
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="awa.draft.reject_denied",
                target_type="awa_plan_draft",
                target_id=str(draft_id),
                status="denied",
                correlation_id=correlation_id_ctx.get(),
                ip_address=ip_address,
                details={"actor_role": actor.role},
            )
            await self.session.commit()
            self._require_ceo_actor(actor, "refuser un brouillon de mission")

        org_id, _ = await self._require_org_and_awa()
        draft = await self.drafts.get_by_id(draft_id)
        if draft is None or draft.organization_id != org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Brouillon Awa introuvable."
            )

        if draft.status not in {"PENDING_CEO_APPROVAL", "NEEDS_CLARIFICATION"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Impossible de refuser un brouillon au statut '{draft.status}'.",
            )

        draft.status = "REJECTED"
        draft.reviewed_by_user_id = actor.id
        draft.reviewed_at = datetime.now(UTC)
        draft.review_reason = payload.reason.strip()

        corr_id = correlation_id_ctx.get()
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="awa.draft.rejected",
            target_type="awa_plan_draft",
            target_id=str(draft.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"reason": draft.review_reason},
        )
        ev = await persist_event(
            self.session,
            event_type="awa.draft_rejected",
            aggregate_type="awa_plan_draft",
            aggregate_id=str(draft.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={"draft_id": str(draft.id), "reason": draft.review_reason},
        )
        await self.session.commit()
        await self.session.refresh(draft)
        await publish_event_to_redis(ev, self.settings)
        return self._serialize_draft(draft)
