from __future__ import annotations

import re
import uuid
from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field


def _contains_kw(text_lower: str, kw: str) -> bool:
    """Word-boundary matcher preventing false positives like 'post' in 'postgresql'."""
    if not kw.isalnum():
        return bool(
            re.search(rf"(?<![a-zA-ZÀ-ÿ0-9]){re.escape(kw)}(?![a-zA-ZÀ-ÿ0-9])", text_lower)
        )
    if len(kw) <= 4:
        return bool(
            re.search(rf"(?<![a-zA-ZÀ-ÿ0-9]){re.escape(kw)}s?(?![a-zA-ZÀ-ÿ0-9])", text_lower)
        )
    return bool(re.search(rf"(?<![a-zA-ZÀ-ÿ0-9]){re.escape(kw)}", text_lower))


class SelectedApprovedSkillRef(BaseModel):
    """Reference to an APPROVED Skill Manager entry attached to a mission draft."""

    skill_id: uuid.UUID
    slug: str
    name: str
    domain: str
    category: str = ""
    score_total: int = Field(default=0, ge=0, le=100)
    sha256_digest: str
    selection_reason: str = ""


class ApprovedSkillCandidate(BaseModel):
    """Read-only projection of a verified APPROVED skill passed to Awa's planner."""

    skill_id: uuid.UUID
    slug: str
    name: str
    description: str = ""
    domain: str
    category: str = ""
    tags: list[str] = Field(default_factory=list)
    compatible_departments: list[str] = Field(default_factory=list)
    score_total: int = Field(default=0, ge=0, le=100)
    sha256_digest: str
    status: str = "APPROVED"
    source_modified_detected: bool = False


class PlannedMissionDraft(BaseModel):
    """Schema-validated mission draft proposed by Awa."""

    ref_index: int
    title: str = Field(..., min_length=3, max_length=180)
    description: str
    objective: str
    department_slug: Literal[
        "management", "development", "audiovisual", "social-media", "opportunities"
    ]
    assigned_agent_slug: Literal["awa", "moussa", "fatou", "aminata", "cheikh"]
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    expected_result: str
    expected_deliverables: list[str]
    acceptance_criteria: list[str]
    requires_ceo_approval: bool = False
    approval_reason: str | None = None
    depends_on_indices: list[int] = Field(default_factory=list)
    depends_on_mission_indices: list[int] = Field(default_factory=list)
    subtasks: list[PlannedMissionDraft] = Field(default_factory=list)
    complexity: Literal["low", "medium", "high", "critical"] = "medium"
    estimated_effort: str = "standard"
    required_competencies: list[str] = Field(default_factory=list)
    selected_skills: list[SelectedApprovedSkillRef] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)


class AwaAnalysisResult(BaseModel):
    """Structured coordination analysis returned by Awa (decoupled from AI provider)."""

    planner_mode: Literal[
        "controlled_simulation",
        "ai_gateway",
        "structured_planner",
        "antigravity_llm",
    ] = "controlled_simulation"
    ai_gateway_connected: bool = False
    provider_name: str | None = None
    model_name: str | None = None
    turn_type: Literal[
        "new_request",
        "clarification",
        "correction",
        "scope_change",
        "plan_generation",
    ] = "new_request"
    request_assessment: Literal["valid", "ambiguous", "incomplete"] = "valid"
    confidence_score: float = Field(default=1.0, ge=0.0, le=1.0)
    detected_intent: str
    summary_reply: str
    reasoning_explanation: str = ""
    uncertainties: list[str] = Field(default_factory=list)
    targeted_departments: list[str]
    objectives: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    deliverables: list[str] = Field(default_factory=list)
    missing_information: list[str]
    clarification_questions: list[str] = Field(default_factory=list)
    sensitive_actions_detected: list[str]
    required_competencies: list[str] = Field(default_factory=list)
    selected_approved_skills: list[SelectedApprovedSkillRef] = Field(default_factory=list)
    skill_gaps: list[str] = Field(default_factory=list)
    overall_complexity: Literal["low", "medium", "high", "critical"] = "medium"
    runtime_used: str | None = None
    usage_stats: dict[str, Any] = Field(default_factory=dict)
    external_conversation_id: str | None = None
    tool_permission_policy: Literal["strict"] = "strict"
    auto_execution_enabled: bool = False
    proposed_missions: list[PlannedMissionDraft]
    dispatched: bool = False


class PlannerPort(ABC):
    """Clean port separating Awa orchestration from planning engine implementations."""

    @abstractmethod
    async def analyze_request(
        self,
        *,
        ceo_message: str,
        conversation_context: str = "",
        approved_skills: list[ApprovedSkillCandidate] | None = None,
    ) -> AwaAnalysisResult:
        """Analyze a CEO message and return a schema-validated coordination proposal."""


class ControlledCoordinatorPlanner(PlannerPort):
    """Phase 3 deterministic coordinator (clearly labeled controlled_simulation)."""

    async def analyze_request(
        self,
        *,
        ceo_message: str,
        conversation_context: str = "",
        approved_skills: list[ApprovedSkillCandidate] | None = None,
    ) -> AwaAnalysisResult:
        text = ceo_message.strip()
        lower = text.lower()

        targeted: list[str] = []
        missions: list[PlannedMissionDraft] = []
        sensitive: list[str] = []
        missing: list[str] = []

        has_dev = any(
            _contains_kw(lower, kw)
            for kw in (
                "app",
                "application",
                "web",
                "site",
                "api",
                "backend",
                "frontend",
                "mobile",
                "développ",
                "develop",
                "code",
                "logiciel",
                "plateforme",
                "saas",
                "bug",
                "architecture",
            )
        )
        has_av = any(
            _contains_kw(lower, kw)
            for kw in (
                "vidéo",
                "video",
                "montage",
                "motion",
                "publicit",
                "spot",
                "youtube",
                "tiktok",
                "reel",
                "short",
                "miniature",
                "visuel",
                "logo",
                "audio",
                "script",
            )
        )
        has_social = any(
            _contains_kw(lower, kw)
            for kw in (
                "social",
                "réseau",
                "reseau",
                "linkedin",
                "instagram",
                "facebook",
                "publication",
                "publier",
                "campagne",
                "éditorial",
                "editorial",
                "communauté",
                "post",
            )
        )
        has_opp = any(
            _contains_kw(lower, kw)
            for kw in (
                "prospect",
                "client",
                "opportunit",
                "commercial",
                "vente",
                "outreach",
                "email",
                "e-mail",
                "devis",
                "partenariat",
                "financement",
                "appel d'offre",
                "incubation",
                "concours",
            )
        )

        if any(
            _contains_kw(lower, kw)
            for kw in ("publier", "publication", "poster", "compte public")
        ):
            sensitive.append("Publication sur compte public (approbation CEO obligatoire).")
        if any(
            _contains_kw(lower, kw)
            for kw in ("envoyer", "prospection", "outreach", "démarch", "email")
        ):
            sensitive.append(
                "Envoi de messages externes / prospection (approbation CEO obligatoire)."
            )
        if any(
            _contains_kw(lower, kw)
            for kw in (
                "déployer",
                "deploiement",
                "production",
                "acheter",
                "budget",
                "payer",
                "contrat",
                "devis",
            )
        ):
            sensitive.append(
                "Dépense, engagement contractuel ou déploiement production "
                "(approbation CEO obligatoire)."
            )

        if len(text.split()) < 6:
            missing.append("Préciser le public cible, les contraintes et l'échéance souhaitée.")
        if not any(
            _contains_kw(lower, kw) for kw in ("pour", "client", "nexora", "cible", "objectif")
        ):
            missing.append(
                "Confirmer s'il s'agit d'un besoin interne NEXORA ou d'un livrable client."
            )

        idx = 0
        av_index: int | None = None
        dev_index: int | None = None

        if has_dev:
            targeted.append("development")
            dev_index = idx
            dev_sensitive = any(kw in lower for kw in ("déployer", "production"))
            missions.append(
                PlannedMissionDraft(
                    ref_index=idx,
                    title="Cadrage technique et livraison Development",
                    description=f"Mission confiée à Moussa suite à la demande du CEO : {text}",
                    objective=(
                        "Analyser la faisabilité, définir les critères d'acceptation et "
                        "structurer le lot technique."
                    ),
                    department_slug="development",
                    assigned_agent_slug="moussa",
                    priority="high" if "urgent" in lower else "normal",
                    expected_result="Spécification technique et plan de lotissement validables.",
                    expected_deliverables=[
                        "Note de cadrage technique",
                        "Découpage des tâches et critères QA",
                    ],
                    acceptance_criteria=[
                        "Faisabilité et risques documentés",
                        "Critères d'acceptation vérifiables définis",
                    ],
                    requires_ceo_approval=dev_sensitive,
                    approval_reason=(
                        "Déploiement production ou impact infrastructure détecté."
                        if dev_sensitive
                        else None
                    ),
                    subtasks=[
                        PlannedMissionDraft(
                            ref_index=100 + idx,
                            title="Analyse des besoins et architecture cible",
                            description="Sous-tâche préparatoire de cadrage avant implémentation.",
                            objective="Formaliser les exigences et contraintes techniques.",
                            department_slug="development",
                            assigned_agent_slug="moussa",
                            priority="normal",
                            expected_result="Document d'exigences validé par Moussa.",
                            expected_deliverables=["Spécification fonctionnelle et technique"],
                            acceptance_criteria=["Périmètre et exclusions explicites"],
                        )
                    ],
                )
            )
            idx += 1

        if has_av:
            targeted.append("audiovisual")
            av_index = idx
            av_sensitive = any(kw in lower for kw in ("acheter", "licence", "budget"))
            missions.append(
                PlannedMissionDraft(
                    ref_index=idx,
                    title="Conception et plan de production Audiovisual",
                    description=f"Mission confiée à Fatou suite à la demande du CEO : {text}",
                    objective=(
                        "Définir le dispositif créatif, le script de base et les formats "
                        "livrables."
                    ),
                    department_slug="audiovisual",
                    assigned_agent_slug="fatou",
                    priority="high" if "urgent" in lower else "normal",
                    expected_result="Plan de production audiovisuel prêt pour exécution contrôlée.",
                    expected_deliverables=[
                        "Concept créatif et brief visuel",
                        "Plan de déclinaison formats longs/courts",
                    ],
                    acceptance_criteria=[
                        "Cohérence avec l'identité NEXORA",
                        "Contrôle qualité narratif et technique défini",
                    ],
                    requires_ceo_approval=av_sensitive,
                    approval_reason=(
                        "Engagement de coût ou licence détecté." if av_sensitive else None
                    ),
                )
            )
            idx += 1

        if has_social:
            targeted.append("social-media")
            deps = (
                [av_index]
                if av_index is not None
                else ([dev_index] if dev_index is not None else [])
            )
            social_sensitive = any(
                kw in lower for kw in ("publier", "publication", "poster", "campagne")
            )
            missions.append(
                PlannedMissionDraft(
                    ref_index=idx,
                    title="Stratégie éditoriale et préparation Social Media",
                    description=f"Mission confiée à Aminata suite à la demande du CEO : {text}",
                    objective=(
                        "Préparer les messages, le calendrier éditorial et les textes sans "
                        "publication automatique."
                    ),
                    department_slug="social-media",
                    assigned_agent_slug="aminata",
                    priority="high" if "urgent" in lower else "normal",
                    expected_result=(
                        "Brouillons de publications et calendrier prêts pour validation CEO."
                    ),
                    expected_deliverables=[
                        "Calendrier éditorial ciblé",
                        "Textes et accroches prêts à relire",
                    ],
                    acceptance_criteria=[
                        "Aucune publication externe sans validation CEO",
                        "Alignement avec les visuels/produits préparés",
                    ],
                    requires_ceo_approval=social_sensitive,
                    approval_reason=(
                        "Publication sur compte public soumise à validation CEO (niveau 4)."
                        if social_sensitive
                        else None
                    ),
                    depends_on_indices=deps,
                )
            )
            idx += 1

        if has_opp:
            targeted.append("opportunities")
            deps = [dev_index] if dev_index is not None and "démo" in lower else []
            opp_sensitive = any(
                kw in lower
                for kw in ("envoyer", "prospection", "outreach", "email", "devis", "contrat")
            )
            missions.append(
                PlannedMissionDraft(
                    ref_index=idx,
                    title="Qualification et préparation d'approche Opportunities",
                    description=f"Mission confiée à Cheikh suite à la demande du CEO : {text}",
                    objective=(
                        "Identifier et qualifier les cibles et préparer les brouillons "
                        "d'approche."
                    ),
                    department_slug="opportunities",
                    assigned_agent_slug="cheikh",
                    priority="high" if "urgent" in lower else "normal",
                    expected_result=(
                        "Liste qualifiée de prospects/opportunités et brouillons de prise "
                        "de contact."
                    ),
                    expected_deliverables=[
                        "Tableau de qualification des cibles",
                        "Brouillons d'e-mails/messages (non envoyés)",
                    ],
                    acceptance_criteria=[
                        "Aucun envoi externe ni engagement commercial sans accord CEO",
                        "Sources et critères de qualification documentés",
                    ],
                    requires_ceo_approval=opp_sensitive,
                    approval_reason=(
                        "Envoi externe ou proposition commerciale soumis à validation CEO."
                        if opp_sensitive
                        else None
                    ),
                    depends_on_indices=deps,
                )
            )
            idx += 1

        if not missions:
            targeted.append("management")
            missions.append(
                PlannedMissionDraft(
                    ref_index=0,
                    title="Cadrage transversal et clarification de la demande",
                    description=f"Demande transmise à Awa : {text}",
                    objective=(
                        "Structurer le besoin du CEO, clarifier les priorités et préparer "
                        "la répartition."
                    ),
                    department_slug="management",
                    assigned_agent_slug="awa",
                    priority="normal",
                    expected_result="Brief structuré prêt pour affectation départementale.",
                    expected_deliverables=["Brief de coordination NEXORA"],
                    acceptance_criteria=[
                        "Objectif, périmètre et département cible confirmés par le CEO"
                    ],
                    requires_ceo_approval=bool(sensitive),
                    approval_reason=sensitive[0] if sensitive else None,
                )
            )

        lead_names = {
            "management": "Awa",
            "development": "Moussa",
            "audiovisual": "Fatou",
            "social-media": "Aminata",
            "opportunities": "Cheikh",
        }
        dept_labels = ", ".join(f"{d} ({lead_names[d]})" for d in targeted)
        summary_lines = [
            f"J'ai analysé votre demande en mode coordination contrôlée "
            f"(Phase 3, hors LLM Phase 4) : {dept_labels}.",
            f"Plan structuré proposé : {len(missions)} mission(s) prête(s) à être "
            "créée(s) et déléguée(s).",
        ]
        if sensitive:
            summary_lines.append("Points de gouvernance détectés : " + " ".join(sensitive))
        if missing:
            summary_lines.append("Précisions recommandées : " + " ".join(missing))
        if conversation_context:
            summary_lines.append("Contexte de conversation pris en compte.")

        return AwaAnalysisResult(
            planner_mode="controlled_simulation",
            ai_gateway_connected=False,
            detected_intent=f"coordination:{'+'.join(targeted)}",
            summary_reply="\n\n".join(summary_lines),
            targeted_departments=targeted,
            missing_information=missing,
            sensitive_actions_detected=sensitive,
            proposed_missions=missions,
            dispatched=False,
        )
