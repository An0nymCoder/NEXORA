from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import correlation_id_ctx, redact_text
from app.database.models.agent import Agent
from app.database.models.conversation import Conversation, ConversationMessage
from app.database.models.plan_draft import AwaPlanDraft
from app.database.models.skill import Skill, SkillReviewHistory
from app.database.models.user import User
from app.modules.ai_gateway import (
    GatewayError,
    GatewayMessage,
    LlmGatewayPort,
    build_planning_gateway,
)
from app.modules.events.event_manager import persist_event, publish_event_to_redis
from app.modules.orchestration.awa_planner import (
    AwaIntelligentPlanner,
    _validate_plan_dag,
    topological_order_drafts,
)
from app.modules.orchestration.delegation_policy import DEPARTMENT_LEAD_MAP
from app.modules.orchestration.llm_planner import (
    LlmGatewayAwaPlanner,
    classify_turn_type,
    enforce_mission_governance_floor,
)
from app.modules.orchestration.planner import (
    ApprovedSkillCandidate,
    AwaAnalysisResult,
    PlannedMissionDraft,
    PlannerPort,
)
from app.modules.skills.importer import (
    SkillImportError,
    SkillSecurityError,
    compute_directory_sha256,
)
from app.repositories.audit_repository import AuditRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.plan_draft_repository import PlanDraftRepository
from app.repositories.skill_repository import SkillRepository
from app.schemas.awa import (
    AwaAnalyzeRequest,
    AwaConversationCreateRequest,
    AwaConversationDetailResponse,
    AwaConversationMessageRequest,
    AwaConversationSummary,
    AwaDraftApproveResponse,
    AwaDraftDecisionRequest,
    AwaDraftListResponse,
    AwaDraftUpdateRequest,
    AwaLlmStatusResponse,
    AwaPlanDraftDetail,
)
from app.schemas.conversations import ConversationMessageItem
from app.schemas.events import EventEnvelope
from app.schemas.missions import MissionCreateRequest, MissionSummary
from app.services.ai_budget_service import AiBudgetService
from app.services.mission_service import MissionService
from app.services.skill_service import SkillService

_SUPPORTED_PROVIDERS = {"antigravity", "ollama"}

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
        llm_gateway: LlmGatewayPort | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.planner: PlannerPort = planner or AwaIntelligentPlanner()
        self.runtime_planner: PlannerPort | None = runtime_planner
        self.llm_gateway: LlmGatewayPort | None = llm_gateway
        self.conversations = ConversationRepository(session)
        self.drafts = PlanDraftRepository(session)
        self.skills = SkillRepository(session)
        self.org_repo = OrganizationRepository(session)
        self.audit = AuditRepository(session)
        self.budget = AiBudgetService(session, settings)

    def _resolve_effective_routing(
        self,
        *,
        requested_provider: str | None,
        requested_model: str | None,
        requested_effort: str | None,
    ) -> tuple[str, str, str]:
        """Server-controlled Awa routing; client overrides rejected unless explicitly allowed."""
        s = self.settings
        default_provider = s.AWA_PLANNER_PROVIDER.strip().lower()
        default_model = s.AWA_PLANNER_MODEL.strip()
        default_effort = s.AWA_PLANNER_EFFORT

        provider = (requested_provider or default_provider).strip().lower()
        if requested_model:
            model = requested_model.strip()
        elif provider == default_provider:
            model = default_model
        elif provider == "ollama":
            model = s.OLLAMA_DEFAULT_MODEL
        else:
            model = default_model
        effort = requested_effort or default_effort

        override_requested = (
            provider != default_provider or model != default_model or effort != default_effort
        )
        if not override_requested:
            if provider == "ollama" and not s.OLLAMA_PLANNING_ENABLED:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="La planification Awa via Ollama n'est pas activée côté serveur.",
                )
            return provider, model, effort

        if not s.AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Le routage fournisseur/modèle/effort d'Awa est contrôlé côté serveur ; "
                    "les overrides client sont désactivés."
                ),
            )
        if provider not in _SUPPORTED_PROVIDERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Fournisseur LLM non supporté : '{provider}'.",
            )
        if provider == "ollama" and not s.OLLAMA_PLANNING_ENABLED:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="La planification Awa via Ollama n'est pas activée côté serveur.",
            )
        allowed_efforts = tuple(
            getattr(s, "AWA_ALLOWED_EFFORTS", ("none", "low", "medium", "high", "xhigh", "max"))
        )
        if effort not in allowed_efforts:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Niveau d'effort '{effort}' non autorisé côté serveur.",
            )
        allowed_models = (
            s.AWA_ALLOWED_ANTIGRAVITY_MODELS
            if provider == "antigravity"
            else s.AWA_ALLOWED_OLLAMA_MODELS
        )
        if model not in allowed_models:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Modèle '{model}' non autorisé pour le fournisseur '{provider}'.",
            )
        return provider, model, effort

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

    async def _verify_skill_live_integrity(
        self,
        sk: Skill,
        *,
        expected_digest: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        context_label: str = "la sélection Awa",
    ) -> tuple[bool, str | None, bool]:
        """Re-verify live quarantine SHA-256 digest; auto-quarantine tampered skills."""
        q_root = self.settings.resolved_skills_quarantine_root
        if not sk.quarantine_path:
            return False, f"Skill '{sk.slug}' exclu : copie de quarantaine non renseignée.", False

        q_path = Path(sk.quarantine_path)
        if not q_path.exists():
            return False, f"Skill '{sk.slug}' exclu : copie de quarantaine absente.", False

        if not q_path.resolve(strict=False).is_relative_to(q_root.resolve()):
            return (
                False,
                f"Skill '{sk.slug}' exclu : copie de quarantaine hors périmètre autorisé.",
                False,
            )

        try:
            digest, _inv, _has, _scripts = compute_directory_sha256(q_path, root_boundary=q_root)
        except (SkillSecurityError, SkillImportError) as exc:
            return (
                False,
                f"Skill '{sk.slug}' exclu : contrôle d'intégrité échoué ({exc}).",
                False,
            )

        digest_mismatch = digest != sk.sha256_digest or (
            expected_digest is not None and digest != expected_digest
        )
        if digest_mismatch:
            sk.source_modified_detected = True
            sk.status = "QUARANTINED"
            self.session.add(
                SkillReviewHistory(
                    skill_id=sk.id,
                    from_status="APPROVED",
                    to_status="QUARANTINED",
                    actor_user_id=actor_user_id,
                    reason=f"Divergence SHA-256 détectée lors de {context_label}.",
                    sha256_at_review=digest,
                    risk_level_at_review=sk.risk_level,
                )
            )
            await self.audit.record(
                actor_user_id=actor_user_id,
                actor_type="user" if actor_user_id else "system",
                action="skill.integrity_failed",
                target_type="skill",
                target_id=str(sk.id),
                status="denied",
                correlation_id=correlation_id_ctx.get(),
                details={
                    "slug": sk.slug,
                    "context": context_label,
                    "expected_digest": expected_digest or sk.sha256_digest,
                    "observed_digest": digest,
                },
            )
            return (
                False,
                f"Skill '{sk.slug}' exclu et rétrogradé en QUARANTINED (SHA-256 modifié).",
                True,
            )
        return True, None, False

    async def _load_verified_approved_skills(
        self, org_id: uuid.UUID, *, commit_revocations: bool = False
    ) -> tuple[list[ApprovedSkillCandidate], list[str]]:
        """Load ONLY APPROVED skills whose quarantine copy passes live SHA-256 verification."""
        rows: list[Skill] = await self.skills.list_skills(
            organization_id=org_id, status="APPROVED", limit=500
        )
        candidates: list[ApprovedSkillCandidate] = []
        warnings: list[str] = []
        revoked_any = False

        for sk in rows:
            if sk.status != "APPROVED" or sk.source_modified_detected:
                continue

            ok, warn, revoked = await self._verify_skill_live_integrity(
                sk, context_label="la sélection Awa"
            )
            if not ok:
                if warn:
                    warnings.append(warn)
                if revoked:
                    revoked_any = True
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
        if commit_revocations and revoked_any:
            # Persist integrity quarantines intentionally instead of piggybacking on error commits.
            await self.session.commit()
        return candidates, warnings

    async def _verify_referenced_skills_for_plan(
        self,
        *,
        org_id: uuid.UUID,
        analysis_skills: list[object],
        missions: list[PlannedMissionDraft],
        actor: User,
        context_label: str,
    ) -> None:
        all_referenced_skills = {
            s.skill_id: s
            for s in [
                *analysis_skills,
                *(s for m in missions for s in m.selected_skills),
                *(s for m in missions for sub in m.subtasks for s in sub.selected_skills),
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
                        "opération bloquée par gouvernance."
                    ),
                )
            ok, warn, revoked = await self._verify_skill_live_integrity(
                sk,
                expected_digest=skill_ref.sha256_digest,
                actor_user_id=actor.id,
                context_label=context_label,
            )
            if not ok:
                if revoked:
                    await self.session.commit()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=warn
                    or (
                        f"Intégrité SHA-256 invalide pour le skill '{skill_ref.slug}' : "
                        "opération bloquée par gouvernance."
                    ),
                )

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
            provider_name=draft.provider_name,
            model_name=draft.model_name,
            turn_type=draft.turn_type,
            usage_stats=dict(draft.usage_stats or {}),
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

        if payload.conversation_id is not None:
            linked_conv = await self.conversations.get_by_id(payload.conversation_id)
            if (
                linked_conv is None
                or linked_conv.organization_id != org_id
                or linked_conv.owner_user_id != actor.id
            ):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable."
                )

        chosen_planner = self.planner
        uses_llm_runtime = False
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
            uses_llm_runtime = True

        approved_skills, _warnings = await self._load_verified_approved_skills(
            org_id, commit_revocations=True
        )
        reservation_id: uuid.UUID | None = None
        if uses_llm_runtime:
            estimated_input = (
                len(payload.ceo_request or "") + len(payload.conversation_context or "")
            ) // 3 + 4096
            max_attempts = 1 + min(1, max(0, self.settings.AI_PLANNER_RETRY_ATTEMPTS))
            min_ttl = max_attempts * self.settings.AI_PLANNER_TIMEOUT_SECONDS + 30
            reservation = await self.budget.reserve(
                organization_id=org_id,
                user_id=actor.id,
                conversation_id=payload.conversation_id,
                provider=self.settings.AWA_PLANNER_PROVIDER,
                model=self.settings.AWA_PLANNER_MODEL,
                estimated_tokens=estimated_input,
                max_attempts=max_attempts,
                ttl_seconds=max(self.settings.AI_RESERVATION_TTL_SECONDS, min_ttl),
                ip_address=ip_address,
            )
            reservation_id = reservation.id
        try:
            analysis = await chosen_planner.analyze_request(
                ceo_message=payload.ceo_request,
                conversation_context=payload.conversation_context,
                approved_skills=approved_skills,
            )
        except BaseException as exc:
            await self.session.rollback()
            if reservation_id is not None:
                await self.budget.release_reservation(
                    reservation_id=reservation_id,
                    reason=f"{type(exc).__name__}: {redact_text(str(exc))}",
                    partial_usage=getattr(exc, "usage", None),
                )
            raise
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
            if analysis.request_assessment == "valid" and len(analysis.proposed_missions) > 0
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
            provider_name=analysis.provider_name,
            model_name=analysis.model_name,
            turn_type=analysis.turn_type,
            usage_stats=dict(analysis.usage_stats or {}),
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

        if reservation_id is not None:
            resolved_usage = await self.budget.commit_reservation(
                reservation_id=reservation_id,
                raw_usage=dict(analysis.usage_stats or {}),
                provider=analysis.provider_name or self.settings.AWA_PLANNER_PROVIDER,
                model=analysis.model_name or self.settings.AWA_PLANNER_MODEL,
                draft_id=draft.id,
                commit=False,
            )
            resolved_dict = resolved_usage.model_dump(mode="json")
            analysis = analysis.model_copy(update={"usage_stats": resolved_dict})
            draft.usage_stats = resolved_dict
            draft.analysis_payload = analysis.model_dump(mode="json")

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
        try:
            await self.session.commit()
        except BaseException:
            await self.session.rollback()
            if reservation_id is not None:
                await self.budget.commit_reservation(
                    reservation_id=reservation_id,
                    raw_usage=dict(analysis.usage_stats or {}),
                    provider=analysis.provider_name or self.settings.AWA_PLANNER_PROVIDER,
                    model=analysis.model_name or self.settings.AWA_PLANNER_MODEL,
                    draft_id=None,
                    commit=True,
                )
            raise
        await self.session.refresh(draft)
        await publish_event_to_redis(ev, self.settings)
        return self._serialize_draft(draft)

    async def list_drafts(
        self, *, actor: User, status_filter: str | None = None
    ) -> AwaDraftListResponse:
        org_id, _ = await self._require_org_and_awa()
        owner_filter = None if actor.role.lower() == "ceo" else actor.id
        rows = await self.drafts.list_drafts(
            organization_id=org_id,
            status=status_filter,
            created_by_user_id=owner_filter,
        )
        counts = await self.drafts.count_by_status(
            org_id, created_by_user_id=owner_filter
        )
        return AwaDraftListResponse(
            items=[self._serialize_draft(d) for d in rows],
            total=len(rows),
            counts_by_status=counts,
        )

    async def get_draft(self, *, draft_id: uuid.UUID, actor: User) -> AwaPlanDraftDetail:
        org_id, _ = await self._require_org_and_awa()
        draft = await self.drafts.get_by_id(draft_id)
        if draft is None or draft.organization_id != org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Brouillon Awa introuvable."
            )
        if actor.role.lower() != "ceo" and draft.created_by_user_id != actor.id:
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

    async def update_draft(
        self,
        *,
        draft_id: uuid.UUID,
        payload: AwaDraftUpdateRequest,
        actor: User,
        ip_address: str | None = None,
    ) -> AwaPlanDraftDetail:
        if actor.role.lower() != "ceo":
            await self.audit.record(
                actor_user_id=actor.id,
                actor_type="user",
                action="awa.draft.update_denied",
                target_type="awa_plan_draft",
                target_id=str(draft_id),
                status="denied",
                correlation_id=correlation_id_ctx.get(),
                ip_address=ip_address,
                details={"actor_role": actor.role},
            )
            await self.session.commit()
            self._require_ceo_actor(actor, "modifier un brouillon de mission")

        org_id, _ = await self._require_org_and_awa()
        draft = await self.drafts.get_by_id_for_update(draft_id)
        if draft is None or draft.organization_id != org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Brouillon Awa introuvable."
            )
        if draft.status not in {"PENDING_CEO_APPROVAL", "NEEDS_CLARIFICATION"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Impossible de modifier un brouillon au statut '{draft.status}'.",
            )

        analysis = AwaAnalysisResult.model_validate(draft.analysis_payload)
        if payload.title is not None:
            draft.title = payload.title.strip()

        if payload.proposed_missions is not None:
            enforced_missions: list[PlannedMissionDraft] = []
            sensitive_hits = list(analysis.sensitive_actions_detected)
            targeted_depts: list[str] = []
            for m in payload.proposed_missions:
                expected_lead = DEPARTMENT_LEAD_MAP.get(m.department_slug)
                if expected_lead is None or m.assigned_agent_slug != expected_lead:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Responsable '{m.assigned_agent_slug}' non autorisé pour "
                            f"'{m.department_slug}' (attendu : '{expected_lead}')."
                        ),
                    )
                for sub in m.subtasks:
                    sub_expected = DEPARTMENT_LEAD_MAP.get(sub.department_slug)
                    if sub_expected is None or sub.assigned_agent_slug != sub_expected:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=(
                                f"Sous-tâche : responsable '{sub.assigned_agent_slug}' "
                                "non autorisé."
                            ),
                        )
                enforced, m_hits = enforce_mission_governance_floor(m)
                for label in m_hits:
                    if label not in sensitive_hits:
                        sensitive_hits.append(label)
                if enforced.department_slug not in targeted_depts:
                    targeted_depts.append(enforced.department_slug)
                enforced_missions.append(enforced)

            try:
                _validate_plan_dag(enforced_missions)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Graphe de dépendances incohérent : {exc}",
                ) from exc

            await self._verify_referenced_skills_for_plan(
                org_id=org_id,
                analysis_skills=analysis.selected_approved_skills,
                missions=enforced_missions,
                actor=actor,
                context_label="la modification CEO du brouillon",
            )

            analysis = analysis.model_copy(
                update={
                    "proposed_missions": enforced_missions,
                    "targeted_departments": targeted_depts,
                    "sensitive_actions_detected": sensitive_hits,
                    "tool_permission_policy": "strict",
                    "auto_execution_enabled": False,
                    "dispatched": False,
                }
            )
            draft.targeted_departments = targeted_depts
            draft.sensitive_actions_detected = sensitive_hits
            draft.analysis_payload = analysis.model_dump(mode="json")
            draft.status = (
                "PENDING_CEO_APPROVAL" if enforced_missions else "NEEDS_CLARIFICATION"
            )

        draft.review_reason = payload.reason.strip()
        corr_id = correlation_id_ctx.get()
        await self.audit.record(
            actor_user_id=actor.id,
            actor_type="user",
            action="awa.draft.updated",
            target_type="awa_plan_draft",
            target_id=str(draft.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "title": draft.title,
                "status": draft.status,
                "proposed_missions": len(analysis.proposed_missions),
                "reason": draft.review_reason,
            },
        )
        ev = await persist_event(
            self.session,
            event_type="awa.draft_updated",
            aggregate_type="awa_plan_draft",
            aggregate_id=str(draft.id),
            actor_id=str(actor.id),
            correlation_id=corr_id,
            payload={
                "draft_id": str(draft.id),
                "status": draft.status,
                "proposed_missions": len(analysis.proposed_missions),
            },
        )
        await self.session.commit()
        await self.session.refresh(draft)
        await publish_event_to_redis(ev, self.settings)
        return self._serialize_draft(draft)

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
        draft = await self.drafts.get_by_id_for_update(draft_id)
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

        # Re-verify every selected skill is still APPROVED, unmodified, and passes live SHA-256
        # even when project_skills_to_workspaces=False.
        await self._verify_referenced_skills_for_plan(
            org_id=org_id,
            analysis_skills=analysis.selected_approved_skills,
            missions=analysis.proposed_missions,
            actor=actor,
            context_label="l'approbation CEO du brouillon",
        )

        try:
            _validate_plan_dag(analysis.proposed_missions)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Graphe de dépendances incohérent : {exc}",
            ) from exc

        mission_svc = MissionService(self.session, self.settings)
        skill_svc = SkillService(session=self.session, settings=self.settings)

        created_by_ref: dict[int, MissionSummary] = {}
        created_all: list[MissionSummary] = []
        pending_events: list[EventEnvelope] = []
        projected_count = 0
        projected_skill_ids_by_mission: dict[uuid.UUID, set[uuid.UUID]] = {}
        approval_now = datetime.now(UTC)

        # Pass 1: create every top-level mission in topological order (single DB transaction)
        ordered_missions = topological_order_drafts(analysis.proposed_missions, validate=False)
        for m_draft in ordered_missions:
            dep_ids = [created_by_ref[idx].id for idx in m_draft.depends_on_indices]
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
                    approval_reason=m_draft.approval_reason,
                    constraints=list(m_draft.constraints),
                    complexity=m_draft.complexity,
                    estimated_effort=m_draft.estimated_effort,
                    required_competencies=list(m_draft.required_competencies),
                    conversation_id=draft.conversation_id,
                    depends_on_mission_ids=dep_ids,
                ),
                actor=actor,
                ip_address=ip_address,
                delegating_agent=awa,
                source_message_id=draft.source_message_id,
                approved_by_user_id=actor.id,
                approved_at=approval_now,
                commit=False,
                out_events=pending_events,
            )
            created_by_ref[m_draft.ref_index] = created
            created_all.append(created)

            parent_skill_ids = {s.skill_id for s in m_draft.selected_skills}
            projected_skill_ids_by_mission[created.id] = parent_skill_ids
            if payload.project_skills_to_workspaces and m_draft.selected_skills:
                skill_ids = [s.skill_id for s in m_draft.selected_skills]
                projected = await skill_svc.distribute_to_mission(
                    mission_id=created.id,
                    skill_ids=skill_ids,
                    rationale=f"Validation CEO du brouillon Awa '{draft.title}'",
                    actor=actor,
                    commit=False,
                )
                projected_count += len(projected)

        # Pass 2: create subtasks; sibling deps and external mission deps resolved to real ids
        for m_draft in ordered_missions:
            created = created_by_ref[m_draft.ref_index]
            parent_skill_ids = projected_skill_ids_by_mission[created.id]
            sub_by_ref: dict[int, MissionSummary] = {}
            for sub in topological_order_drafts(m_draft.subtasks, validate=False):
                sub_dep_ids = [sub_by_ref[idx].id for idx in sub.depends_on_indices]
                sub_dep_ids.extend(
                    created_by_ref[idx].id for idx in sub.depends_on_mission_indices
                )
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
                        approval_reason=sub.approval_reason,
                        constraints=list(sub.constraints),
                        complexity=sub.complexity,
                        estimated_effort=sub.estimated_effort,
                        required_competencies=list(sub.required_competencies),
                        parent_mission_id=created.id,
                        conversation_id=draft.conversation_id,
                        depends_on_mission_ids=sub_dep_ids,
                    ),
                    actor=actor,
                    ip_address=ip_address,
                    delegating_agent=awa,
                    source_message_id=draft.source_message_id,
                    approved_by_user_id=actor.id,
                    approved_at=approval_now,
                    commit=False,
                    out_events=pending_events,
                )
                sub_by_ref[sub.ref_index] = created_sub
                created_all.append(created_sub)
                distinct_sub_skills = [
                    s.skill_id for s in sub.selected_skills if s.skill_id not in parent_skill_ids
                ]
                if payload.project_skills_to_workspaces and distinct_sub_skills:
                    sub_projected = await skill_svc.distribute_to_mission(
                        mission_id=created_sub.id,
                        skill_ids=distinct_sub_skills,
                        rationale=(
                            f"Validation CEO sous-tâche '{sub.title}' (brouillon '{draft.title}')"
                        ),
                        actor=actor,
                        commit=False,
                    )
                    projected_count += len(sub_projected)

        updated_analysis = dict(draft.analysis_payload)
        updated_analysis["dispatched"] = True
        updated_analysis["auto_execution_enabled"] = False
        draft.analysis_payload = updated_analysis
        draft.status = "APPROVED"
        draft.reviewed_by_user_id = actor.id
        draft.reviewed_at = approval_now
        draft.review_reason = payload.reason.strip()
        draft.created_mission_ids = [str(m.id) for m in created_all]

        if draft.conversation_id is not None:
            conv = await self.conversations.get_by_id(draft.conversation_id)
            if conv is not None and conv.organization_id == org_id:
                conv.analysis_state = "approved"
                conv.updated_at = approval_now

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
        pending_events.append(ev)
        await self.session.commit()
        await self.session.refresh(draft)
        for pending_ev in pending_events:
            await publish_event_to_redis(pending_ev, self.settings)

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
        draft = await self.drafts.get_by_id_for_update(draft_id)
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

        if draft.conversation_id is not None:
            conv = await self.conversations.get_by_id(draft.conversation_id)
            if conv is not None and conv.organization_id == org_id:
                conv.analysis_state = "rejected"
                conv.updated_at = datetime.now(UTC)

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

    async def get_llm_status(self) -> AwaLlmStatusResponse:
        """Return configured AI Gateway provider/model, ledger usage, and safety locks."""
        org = await self.org_repo.get_organization_by_slug("nexora")
        usage_summary: dict[str, object] = {}
        if org is not None:
            usage_summary = await self.budget.get_monthly_status(organization_id=org.id)
        usd_on = self.settings.AI_MONTHLY_BUDGET_USD > 0
        tok_on = self.settings.AI_MONTHLY_TOKEN_LIMIT > 0
        if usd_on and tok_on:
            protection = "usd+tokens"
        elif usd_on:
            protection = "usd"
        elif tok_on:
            protection = "tokens"
        else:
            protection = "disabled"
        return AwaLlmStatusResponse(
            provider=self.settings.AWA_PLANNER_PROVIDER,
            model=self.settings.AWA_PLANNER_MODEL,
            effort=self.settings.AWA_PLANNER_EFFORT,
            default_provider=self.settings.AI_DEFAULT_PROVIDER,
            default_model=self.settings.AI_DEFAULT_MODEL,
            planning_llm_enabled=self.settings.ANTIGRAVITY_PLANNING_ENABLED,
            ollama_planning_enabled=self.settings.OLLAMA_PLANNING_ENABLED,
            mission_runtime_enabled=self.settings.ANTIGRAVITY_RUNTIME_ENABLED,
            retry_attempts=self.settings.AI_PLANNER_RETRY_ATTEMPTS,
            timeout_seconds=self.settings.AI_PLANNER_TIMEOUT_SECONDS,
            max_conversation_turns=self.settings.AI_MAX_CONVERSATION_TURNS,
            monthly_budget_usd=self.settings.AI_MONTHLY_BUDGET_USD,
            monthly_token_limit=self.settings.AI_MONTHLY_TOKEN_LIMIT,
            budget_protection=protection,
            client_override_allowed=self.settings.AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE,
            monthly_usage=usage_summary,
            available_providers=sorted(_SUPPORTED_PROVIDERS),
        )

    async def _to_conv_summary(self, conv: Conversation) -> AwaConversationSummary:
        msg_count = await self.conversations.count_messages(conv.id)
        drafts_rows = await self.drafts.list_drafts(
            organization_id=conv.organization_id,
            conversation_id=conv.id,
            limit=50,
        )
        return AwaConversationSummary(
            id=conv.id,
            title=conv.title,
            status=conv.status,
            context_summary=conv.context_summary,
            analysis_state=conv.analysis_state,
            identified_objectives=list(conv.identified_objectives or []),
            identified_constraints=list(conv.identified_constraints or []),
            missing_information=list(conv.missing_information or []),
            planning_context=dict(conv.planning_context or {}),
            message_count=msg_count,
            drafts_count=len(drafts_rows),
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )

    async def list_awa_conversations(self, *, owner: User) -> list[AwaConversationSummary]:
        org_id, _ = await self._require_org_and_awa()
        rows = await self.conversations.list_by_owner(owner.id)
        return [await self._to_conv_summary(c) for c in rows if c.organization_id == org_id]

    async def get_awa_conversation_detail(
        self, *, conversation_id: uuid.UUID, owner: User
    ) -> AwaConversationDetailResponse:
        org_id, _ = await self._require_org_and_awa()
        conv = await self.conversations.get_by_id(conversation_id)
        if conv is None or conv.organization_id != org_id or conv.owner_user_id != owner.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Conversation introuvable."
            )
        msgs = await self.conversations.list_messages(conv.id)
        drafts_rows = await self.drafts.list_drafts(
            organization_id=conv.organization_id,
            conversation_id=conv.id,
            limit=50,
        )
        return AwaConversationDetailResponse(
            conversation=await self._to_conv_summary(conv),
            messages=[ConversationMessageItem.model_validate(m) for m in msgs],
            drafts=[self._serialize_draft(d) for d in drafts_rows],
        )

    async def create_awa_conversation(
        self,
        *,
        payload: AwaConversationCreateRequest,
        owner: User,
        ip_address: str | None = None,
    ) -> AwaConversationDetailResponse:
        org_id, awa = await self._require_org_and_awa()
        corr_id = correlation_id_ctx.get()
        provider_eff, model_eff, _effort_eff = self._resolve_effective_routing(
            requested_provider=payload.provider,
            requested_model=payload.model,
            requested_effort=payload.effort,
        )

        conv = Conversation(
            organization_id=org_id,
            owner_user_id=owner.id,
            agent_id=awa.id,
            title=payload.title.strip(),
            status="active",
            context_summary="",
            analysis_state="idle",
            identified_objectives=[],
            identified_constraints=[],
            missing_information=[],
            planning_context={
                "provider": provider_eff,
                "model": model_eff,
                "turn_count": 0,
            },
        )
        self.session.add(conv)
        await self.session.flush()

        await self.audit.record(
            actor_user_id=owner.id,
            actor_type="user",
            action="awa.conversation.created",
            target_type="conversation",
            target_id=str(conv.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={"title": conv.title},
        )
        await self.session.commit()
        await self.session.refresh(conv)

        if payload.initial_message:
            return await self.send_awa_conversation_message(
                conversation_id=conv.id,
                payload=AwaConversationMessageRequest(
                    content=payload.initial_message,
                    provider=payload.provider,
                    model=payload.model,
                    effort=payload.effort,
                    generate_plan=payload.generate_plan,
                ),
                owner=owner,
                ip_address=ip_address,
            )

        return await self.get_awa_conversation_detail(conversation_id=conv.id, owner=owner)

    async def send_awa_conversation_message(
        self,
        *,
        conversation_id: uuid.UUID,
        payload: AwaConversationMessageRequest,
        owner: User,
        ip_address: str | None = None,
    ) -> AwaConversationDetailResponse:
        org_id, awa = await self._require_org_and_awa()
        # Lock Conversation row first to prevent concurrent AI_MAX_CONVERSATION_TURNS races.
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
        max_msgs = self.settings.AI_MAX_CONVERSATION_TURNS * 2
        if len(prior_messages) >= max_msgs:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Limite de {self.settings.AI_MAX_CONVERSATION_TURNS} tours atteinte pour "
                    "cette conversation ; ouvrez une nouvelle conversation."
                ),
            )

        effective_provider, effective_model, effective_effort = self._resolve_effective_routing(
            requested_provider=payload.provider,
            requested_model=payload.model,
            requested_effort=payload.effort,
        )

        # Single-layer retry cap matching LlmGatewayAwaPlanner (max 1 repair retry).
        reservation_max_attempts = 1 + min(1, max(0, self.settings.AI_PLANNER_RETRY_ATTEMPTS))
        min_ttl_seconds = (
            reservation_max_attempts * self.settings.AI_PLANNER_TIMEOUT_SECONDS + 30
        )
        estimated_conv_tokens = (
            8000
            + len(payload.content or "")
            + sum(len(m.content or "") for m in prior_messages)
        ) // 3 + 4096
        reservation = await self.budget.reserve(
            organization_id=org_id,
            user_id=owner.id,
            conversation_id=conv.id,
            provider=effective_provider,
            model=effective_model,
            estimated_tokens=estimated_conv_tokens,
            max_attempts=reservation_max_attempts,
            ttl_seconds=max(self.settings.AI_RESERVATION_TTL_SECONDS, min_ttl_seconds),
            ip_address=ip_address,
        )
        reservation_id = reservation.id
        conv_id = conv.id
        owner_id = owner.id

        corr_id = correlation_id_ctx.get()
        ceo_text = payload.content.strip()
        turn_type = classify_turn_type(
            ceo_message=ceo_text,
            prior_messages_count=len(prior_messages),
            analysis_state=conv.analysis_state,
            generate_plan_requested=payload.generate_plan,
        )

        # Build isolated history strictly from THIS conversation (authoritative backend source).
        history_msgs = [
            GatewayMessage(
                role="user" if m.sender_type == "ceo" else "assistant",
                content=m.content,
            )
            for m in prior_messages[-12:]
            if m.content.strip()
        ]
        prior_ctx = dict(conv.planning_context or {})
        conv_state = {
            "analysis_state": conv.analysis_state,
            "identified_objectives": list(conv.identified_objectives or []),
            "identified_constraints": list(conv.identified_constraints or []),
            "missing_information": list(conv.missing_information or []),
            "deliverables": list(prior_ctx.get("deliverables") or []),
        }

        # Persist any SHA-256 quarantine revocations explicitly before LLM call (never piggybacked
        # onto release_reservation). Keep ceo_msg out of the session until LLM completes.
        approved_skills, skill_warnings = await self._load_verified_approved_skills(
            org_id, commit_revocations=True
        )
        gateway = self.llm_gateway or build_planning_gateway(
            settings=self.settings,
            provider_override=effective_provider,
        )
        llm_planner = LlmGatewayAwaPlanner(
            gateway=gateway,
            provider=effective_provider,
            model=effective_model,
            effort=effective_effort,  # type: ignore[arg-type]
            timeout_seconds=self.settings.AI_PLANNER_TIMEOUT_SECONDS,
            retry_attempts=self.settings.AI_PLANNER_RETRY_ATTEMPTS,
            max_output_bytes=self.settings.RUNTIME_MAX_OUTPUT_BYTES,
            conversation_history=history_msgs,
            conversation_state=conv_state,
            turn_type=turn_type,
            external_conversation_id=None,
            tampered_skill_warnings=skill_warnings,
        )

        try:
            analysis = await llm_planner.analyze_request(
                ceo_message=ceo_text,
                approved_skills=approved_skills,
            )
        except GatewayError as exc:
            await self.session.rollback()
            await self.budget.release_reservation(
                reservation_id=reservation_id,
                reason=f"{exc.error_code}: {redact_text(str(exc))}",
                partial_usage=exc.usage,
                provider=effective_provider,
                model=effective_model,
            )
            # Explicit separate commit flow preserving the CEO turn & error audit on GatewayError.
            self.session.add(
                ConversationMessage(
                    conversation_id=conv_id,
                    sender_type="ceo",
                    sender_user_id=owner_id,
                    content=ceo_text,
                    structured_payload={"turn_type": turn_type, "llm_error_code": exc.error_code},
                    correlation_id=corr_id,
                )
            )
            await self.audit.record(
                actor_user_id=owner_id,
                actor_type="user",
                action="awa.llm.error",
                target_type="conversation",
                target_id=str(conv_id),
                status="failure",
                organization_id=org_id,
                correlation_id=corr_id,
                ip_address=ip_address,
                details={
                    "provider": effective_provider,
                    "model": effective_model,
                    "error_code": exc.error_code,
                    "detail": redact_text(str(exc)),
                },
            )
            await self.session.commit()
            raise HTTPException(
                status_code=exc.status_code,
                detail=redact_text(str(exc)),
            ) from exc
        except BaseException as exc:
            await self.session.rollback()
            await self.budget.release_reservation(
                reservation_id=reservation_id,
                reason=f"{type(exc).__name__}: {redact_text(str(exc))}",
                partial_usage=getattr(exc, "usage", None),
                provider=effective_provider,
                model=effective_model,
            )
            raise

        # Re-lock conversation row after external LLM await before mutating state & saving draft.
        conv = (
            await self.session.execute(
                select(Conversation)
                .where(
                    Conversation.id == conversation_id,
                    Conversation.organization_id == org_id,
                )
                .with_for_update()
            )
        ).scalar_one()

        # Enforce immutable backend governance locks
        analysis = analysis.model_copy(
            update={
                "tool_permission_policy": "strict",
                "auto_execution_enabled": False,
                "dispatched": False,
            }
        )
        verified_ids = {s.skill_id for s in approved_skills}
        valid_skill_dicts = [
            ref.model_dump(mode="json")
            for ref in analysis.selected_approved_skills
            if ref.skill_id in verified_ids
        ]

        ceo_msg = ConversationMessage(
            conversation_id=conv.id,
            sender_type="ceo",
            sender_user_id=owner.id,
            content=ceo_text,
            structured_payload={"turn_type": turn_type},
            correlation_id=corr_id,
        )
        self.session.add(ceo_msg)
        awa_msg = ConversationMessage(
            conversation_id=conv.id,
            sender_type="agent",
            sender_agent_id=awa.id,
            content=analysis.summary_reply,
            structured_payload=analysis.model_dump(mode="json"),
            correlation_id=corr_id,
        )
        self.session.add(awa_msg)
        await self.session.flush()

        draft_status = (
            "PENDING_CEO_APPROVAL"
            if analysis.request_assessment == "valid" and len(analysis.proposed_missions) > 0
            else "NEEDS_CLARIFICATION"
        )
        new_analysis_state = (
            "draft_generated"
            if draft_status == "PENDING_CEO_APPROVAL"
            else "clarifying"
        )

        draft = AwaPlanDraft(
            organization_id=org_id,
            conversation_id=conv.id,
            source_message_id=awa_msg.id,
            created_by_user_id=owner.id,
            title=conv.title,
            ceo_request=ceo_text,
            conversation_context="\n".join(
                f"{m.role}: {m.content[:200]}" for m in history_msgs[-4:]
            ),
            status=draft_status,
            request_assessment=analysis.request_assessment,
            planner_mode=analysis.planner_mode,
            provider_name=effective_provider,
            model_name=effective_model,
            turn_type=turn_type,
            usage_stats=dict(analysis.usage_stats or {}),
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

        if draft_status == "PENDING_CEO_APPROVAL":
            await self.drafts.supersede_pending_for_conversation(
                organization_id=org_id,
                conversation_id=conv.id,
                exclude_draft_id=draft.id,
            )

        resolved_usage = await self.budget.commit_reservation(
            reservation_id=reservation_id,
            raw_usage=dict(analysis.usage_stats or {}),
            provider=effective_provider,
            model=effective_model,
            draft_id=draft.id,
            commit=False,
        )
        resolved_dict = resolved_usage.model_dump(mode="json")
        analysis = analysis.model_copy(update={"usage_stats": resolved_dict})
        analysis_json = analysis.model_dump(mode="json")
        draft.usage_stats = resolved_dict
        draft.analysis_payload = analysis_json
        awa_msg.structured_payload = analysis_json

        prior_ctx = dict(conv.planning_context or {})
        turn_count = int(prior_ctx.get("turn_count") or 0) + 1
        conv.analysis_state = new_analysis_state
        conv.identified_objectives = list(
            analysis.objectives or conv.identified_objectives or []
        )
        conv.identified_constraints = list(
            analysis.constraints or conv.identified_constraints or []
        )
        conv.missing_information = list(analysis.missing_information)
        conv.planning_context = {
            "provider": effective_provider,
            "model": effective_model,
            "turn_count": turn_count,
            "last_turn_type": turn_type,
            "deliverables": list(analysis.deliverables or prior_ctx.get("deliverables") or []),
            "required_competencies": list(
                analysis.required_competencies or prior_ctx.get("required_competencies") or []
            ),
            "selected_approved_skills": (
                valid_skill_dicts or list(prior_ctx.get("selected_approved_skills") or [])
            ),
            "skill_gaps": list(analysis.skill_gaps or prior_ctx.get("skill_gaps") or []),
            "last_draft_id": str(draft.id),
        }
        conv.context_summary = (
            f"État : {new_analysis_state} ({turn_type}) | "
            f"Départements : {', '.join(analysis.targeted_departments) or 'en clarification'}"
        )
        conv.updated_at = datetime.now(UTC)

        await self.audit.record(
            actor_user_id=owner.id,
            actor_type="user",
            action="awa.conversation.turn",
            target_type="conversation",
            target_id=str(conv.id),
            status="success",
            correlation_id=corr_id,
            ip_address=ip_address,
            details={
                "turn_type": turn_type,
                "provider": effective_provider,
                "model": effective_model,
                "analysis_state": new_analysis_state,
                "draft_id": str(draft.id),
                "proposed_missions": len(analysis.proposed_missions),
                "auto_execution_enabled": False,
            },
        )
        ev_turn = await persist_event(
            self.session,
            event_type="awa.conversation_turn",
            aggregate_type="conversation",
            aggregate_id=str(conv.id),
            actor_id=str(owner.id),
            correlation_id=corr_id,
            payload={
                "conversation_id": str(conv.id),
                "draft_id": str(draft.id),
                "turn_type": turn_type,
                "analysis_state": new_analysis_state,
            },
        )
        ev_plan = await persist_event(
            self.session,
            event_type="awa.plan_created",
            aggregate_type="awa_plan_draft",
            aggregate_id=str(draft.id),
            actor_id=str(owner.id),
            correlation_id=corr_id,
            payload={
                "draft_id": str(draft.id),
                "conversation_id": str(conv.id),
                "status": draft.status,
                "request_assessment": draft.request_assessment,
                "proposed_missions": len(analysis.proposed_missions),
            },
        )
        try:
            await self.session.commit()
        except BaseException:
            await self.session.rollback()
            await self.budget.commit_reservation(
                reservation_id=reservation_id,
                raw_usage=resolved_dict,
                provider=effective_provider,
                model=effective_model,
                draft_id=None,
                commit=True,
            )
            raise
        await publish_event_to_redis(ev_turn, self.settings)
        await publish_event_to_redis(ev_plan, self.settings)

        return await self.get_awa_conversation_detail(conversation_id=conv_id, owner=owner)
