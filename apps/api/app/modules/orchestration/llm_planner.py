from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.modules.ai_gateway.port import (
    GatewayInvalidOutputError,
    GatewayMessage,
    GatewayRequest,
    LlmGatewayPort,
)
from app.modules.orchestration.awa_planner import _validate_plan_dag
from app.modules.orchestration.delegation_policy import DEPARTMENT_LEAD_MAP
from app.modules.orchestration.planner import (
    ApprovedSkillCandidate,
    AwaAnalysisResult,
    PlannedMissionDraft,
    PlannerPort,
    SelectedApprovedSkillRef,
)

TurnType = Literal[
    "new_request",
    "clarification",
    "correction",
    "scope_change",
    "plan_generation",
]


def classify_turn_type(
    *,
    ceo_message: str,
    prior_messages_count: int,
    analysis_state: str,
    generate_plan_requested: bool = False,
) -> TurnType:
    """Classify the CEO's conversational turn cleanly using explicit intent cues."""
    if generate_plan_requested:
        return "plan_generation"
    lower = ceo_message.strip().lower()

    if any(
        kw in lower
        for kw in (
            "génère le plan",
            "genere le plan",
            "générer le plan",
            "produis le plan",
            "produire le plan",
            "crée le brouillon",
            "cree le brouillon",
            "finalise le plan",
            "génère le brouillon",
        )
    ):
        return "plan_generation"

    if prior_messages_count == 0 or analysis_state == "idle":
        return "new_request"

    if any(
        kw in lower
        for kw in (
            "correction",
            "corrige",
            "finalement non",
            "non,",
            "pas de ",
            "remplace ",
            "plutôt ",
            "plutot ",
            "en fait ",
            "rectif",
        )
    ):
        return "correction"

    if any(
        kw in lower
        for kw in (
            "ajoute",
            "ajouter",
            "en plus",
            "retire",
            "supprime",
            "périmètre",
            "perimetre",
            "change ",
            "modifie",
            "finalement",
            "priorité",
            "budget",
        )
    ):
        return "scope_change"

    return "clarification"


class _ConversationalLlmPlanSchema(BaseModel):
    """Strict JSON schema expected from the real LLM Gateway for Awa planning."""

    request_assessment: Literal["valid", "ambiguous", "incomplete"] = "valid"
    confidence_score: float = Field(default=0.85, ge=0.0, le=1.0)
    detected_intent: str = Field(..., min_length=2, max_length=200)
    summary_reply: str = Field(..., min_length=3, max_length=6000)
    reasoning_explanation: str = Field(default="", max_length=4000)
    uncertainties: list[str] = Field(default_factory=list)
    targeted_departments: list[str] = Field(default_factory=list)
    objectives: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    deliverables: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    sensitive_actions_detected: list[str] = Field(default_factory=list)
    required_competencies: list[str] = Field(default_factory=list)
    selected_skill_slugs: list[str] = Field(default_factory=list)
    skill_gaps: list[str] = Field(default_factory=list)
    overall_complexity: Literal["low", "medium", "high", "critical"] = "medium"
    proposed_missions: list[PlannedMissionDraft] = Field(default_factory=list)


class LlmGatewayAwaPlanner(PlannerPort):
    """Real AI-Gateway-backed conversational planner for Awa with strict backend validation."""

    def __init__(
        self,
        *,
        gateway: LlmGatewayPort,
        provider: str,
        model: str,
        effort: Literal["none", "low", "medium", "high", "xhigh", "max"] = "low",
        timeout_seconds: int = 60,
        retry_attempts: int = 2,
        max_output_bytes: int = 524_288,
        conversation_history: list[GatewayMessage] | None = None,
        conversation_state: dict[str, Any] | None = None,
        turn_type: TurnType = "new_request",
        external_conversation_id: str | None = None,
        tampered_skill_warnings: list[str] | None = None,
    ) -> None:
        self.gateway = gateway
        self.provider = provider
        self.model = model
        self.effort = effort
        self.timeout_seconds = timeout_seconds
        self.retry_attempts = retry_attempts
        self.max_output_bytes = max_output_bytes
        self.conversation_history = list(conversation_history or [])
        self.conversation_state = dict(conversation_state or {})
        self.turn_type: TurnType = turn_type
        self.external_conversation_id = external_conversation_id
        self.tampered_skill_warnings = list(tampered_skill_warnings or [])

    def _build_system_prompt(self, verified_skills: list[ApprovedSkillCandidate]) -> str:
        skills_catalog = [
            {
                "slug": s.slug,
                "domain": s.domain,
                "category": s.category,
                "description": s.description[:200],
                "score_total": s.score_total,
            }
            for s in verified_skills
        ]
        state_json = json.dumps(self.conversation_state, ensure_ascii=False)
        catalog_json = json.dumps(skills_catalog, ensure_ascii=False)
        return (
            "Tu es Awa, Secrétaire Générale IA de NEXORA.\n"
            "Tu dialogues avec le Founder & CEO pour clarifier ses demandes complexes et "
            "produire des brouillons de missions structurés.\n"
            "Règles de gouvernance impératives :\n"
            "1. Tu ne dois JAMAIS exécuter de mission ni activer les 18 spécialistes (Phase 2).\n"
            "2. Responsables uniques autorisés : "
            "management->awa, development->moussa, audiovisual->fatou, "
            "social-media->aminata, opportunities->cheikh.\n"
            "3. Tu ne peux recommander QUE des slugs présents dans la liste des skills APPROVED "
            f"ci-dessous. Si aucun skill ne convient, laisse selected_skill_slugs vide et "
            "remplis skill_gaps.\n"
            "4. Si la demande est ambiguë ou incomplète, définis request_assessment='ambiguous' "
            "ou 'incomplete', pose des clarification_questions précises et laisse "
            "proposed_missions=[].\n"
            "5. Toute réponse doit être un objet JSON strictement conforme au schéma.\n\n"
            f"Type de tour détecté : {self.turn_type}\n"
            f"État mémorisé de cette conversation : {state_json}\n"
            f"Skills APPROVED disponibles : {catalog_json}"
        )

    def _validate_and_sanitize_output(
        self,
        *,
        raw_struct: dict[str, Any],
        by_slug: dict[str, ApprovedSkillCandidate],
        is_simulated: bool,
        provider: str,
        model: str,
        usage_dict: dict[str, Any],
        external_conversation_id: str | None,
    ) -> AwaAnalysisResult:
        try:
            parsed = _ConversationalLlmPlanSchema.model_validate(raw_struct)
        except ValidationError as exc:
            raise GatewayInvalidOutputError(f"Schéma JSON LLM invalide : {exc}") from exc

        # Enforce Phase-1 lead invariants and acyclic DAG
        for m in parsed.proposed_missions:
            expected_lead = DEPARTMENT_LEAD_MAP.get(m.department_slug)
            if expected_lead is None or m.assigned_agent_slug != expected_lead:
                raise GatewayInvalidOutputError(
                    f"Responsable '{m.assigned_agent_slug}' non autorisé pour "
                    f"'{m.department_slug}' (attendu : '{expected_lead}')."
                )
            for sub in m.subtasks:
                sub_expected = DEPARTMENT_LEAD_MAP.get(sub.department_slug)
                if sub_expected is None or sub.assigned_agent_slug != sub_expected:
                    raise GatewayInvalidOutputError(
                        f"Sous-tâche : responsable '{sub.assigned_agent_slug}' non autorisé."
                    )

        try:
            _validate_plan_dag(parsed.proposed_missions)
        except ValueError as exc:
            raise GatewayInvalidOutputError(f"Dépendances cycliques ou invalides : {exc}") from exc

        # Backend exclusively filters APPROVED skills and reports tampered/rejected ones
        selected_refs: list[SelectedApprovedSkillRef] = []
        seen_slugs: set[str] = set()
        rejected_suggestions: list[str] = []

        for slug in parsed.selected_skill_slugs:
            candidate = by_slug.get(slug)
            if candidate is None:
                rejected_suggestions.append(slug)
                continue
            if slug not in seen_slugs:
                seen_slugs.add(slug)
                selected_refs.append(
                    SelectedApprovedSkillRef(
                        skill_id=candidate.skill_id,
                        slug=candidate.slug,
                        name=candidate.name,
                        domain=candidate.domain,
                        category=candidate.category,
                        score_total=candidate.score_total,
                        sha256_digest=candidate.sha256_digest,
                        selection_reason=(
                            f"Recommandé par Awa ({model}) et validé APPROVED par le Skill Manager."
                        ),
                    )
                )

        sanitized_missions: list[PlannedMissionDraft] = []
        for mission in parsed.proposed_missions:
            filtered_mission_skills: list[SelectedApprovedSkillRef] = []
            for ref in mission.selected_skills:
                cand = by_slug.get(ref.slug)
                if cand is None:
                    if ref.slug not in rejected_suggestions:
                        rejected_suggestions.append(ref.slug)
                    continue
                filtered_mission_skills.append(
                    SelectedApprovedSkillRef(
                        skill_id=cand.skill_id,
                        slug=cand.slug,
                        name=cand.name,
                        domain=cand.domain,
                        category=cand.category,
                        score_total=cand.score_total,
                        sha256_digest=cand.sha256_digest,
                        selection_reason=ref.selection_reason or "Vérifié APPROVED.",
                    )
                )
            sanitized_missions.append(
                mission.model_copy(update={"selected_skills": filtered_mission_skills})
            )

        gaps = list(parsed.skill_gaps)
        if rejected_suggestions:
            gaps.append(
                "Skills non APPROVED ou introuvables exclus par gouvernance : "
                + ", ".join(sorted(set(rejected_suggestions)))
            )
        gaps.extend(w for w in self.tampered_skill_warnings if w not in gaps)
        if not by_slug and parsed.request_assessment == "valid" and not gaps:
            gaps.append("Aucun skill APPROVED disponible dans le Skill Manager.")

        return AwaAnalysisResult(
            planner_mode="antigravity_llm" if provider == "antigravity" else "ai_gateway",
            ai_gateway_connected=not is_simulated,
            provider_name=provider,
            model_name=model,
            turn_type=self.turn_type,
            request_assessment=parsed.request_assessment,
            confidence_score=parsed.confidence_score,
            detected_intent=parsed.detected_intent,
            summary_reply=parsed.summary_reply,
            reasoning_explanation=parsed.reasoning_explanation,
            uncertainties=list(parsed.uncertainties),
            targeted_departments=list(parsed.targeted_departments),
            objectives=list(parsed.objectives),
            constraints=list(parsed.constraints),
            deliverables=list(parsed.deliverables),
            missing_information=list(parsed.missing_information),
            clarification_questions=list(parsed.clarification_questions),
            sensitive_actions_detected=list(parsed.sensitive_actions_detected),
            required_competencies=list(parsed.required_competencies),
            selected_approved_skills=selected_refs,
            skill_gaps=gaps,
            overall_complexity=parsed.overall_complexity,
            runtime_used=f"{provider}:{model}",
            usage_stats=usage_dict,
            external_conversation_id=external_conversation_id,
            tool_permission_policy="strict",
            auto_execution_enabled=False,
            proposed_missions=sanitized_missions,
            dispatched=False,
        )

    async def analyze_request(
        self,
        *,
        ceo_message: str,
        conversation_context: str = "",
        approved_skills: list[ApprovedSkillCandidate] | None = None,
    ) -> AwaAnalysisResult:
        verified_skills = [
            s
            for s in (approved_skills or [])
            if s.status == "APPROVED" and not s.source_modified_detected
        ]
        by_slug = {s.slug: s for s in verified_skills}

        messages = list(self.conversation_history)
        user_content = ceo_message.strip()
        if conversation_context and not messages:
            user_content = f"Contexte :\n{conversation_context}\n\nDemande CEO :\n{user_content}"
        messages.append(GatewayMessage(role="user", content=user_content))

        req = GatewayRequest(
            provider=self.provider,
            model=self.model,
            system_prompt=self._build_system_prompt(verified_skills),
            messages=messages,
            json_schema=_ConversationalLlmPlanSchema.model_json_schema(),
            timeout_seconds=self.timeout_seconds,
            max_output_bytes=self.max_output_bytes,
            retry_attempts=self.retry_attempts,
            effort=self.effort,
            external_conversation_id=self.external_conversation_id,
            allowed_skill_slugs=sorted(by_slug.keys()),
        )

        # Bounded recovery loop if Pydantic/DAG/RBAC post-validation rejects the structured JSON
        last_validation_err: GatewayInvalidOutputError | None = None
        max_schema_attempts = 1 + min(1, max(0, self.retry_attempts))
        for attempt in range(max_schema_attempts):
            if attempt > 0 and last_validation_err is not None:
                req = req.model_copy(
                    update={
                        "messages": [
                            *req.messages,
                            GatewayMessage(
                                role="user",
                                content=(
                                    f"Correction requise ({last_validation_err}). "
                                    "Retourne un JSON valide respectant les responsables Phase 1, "
                                    "un DAG sans cycle et les champs du schéma."
                                ),
                            ),
                        ]
                    }
                )
            gw_resp = await self.gateway.generate_structured(req)
            try:
                return self._validate_and_sanitize_output(
                    raw_struct=gw_resp.structured_output,
                    by_slug=by_slug,
                    is_simulated=gw_resp.is_simulated,
                    provider=gw_resp.provider,
                    model=gw_resp.model,
                    usage_dict=gw_resp.usage.model_dump(),
                    external_conversation_id=gw_resp.external_conversation_id,
                )
            except GatewayInvalidOutputError as exc:
                last_validation_err = exc

        assert last_validation_err is not None
        raise last_validation_err
