from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Literal

from app.modules.orchestration.delegation_policy import DEPARTMENT_LEAD_MAP
from app.modules.orchestration.planner import (
    ApprovedSkillCandidate,
    AwaAnalysisResult,
    PlannedMissionDraft,
    PlannerPort,
    SelectedApprovedSkillRef,
)

_STOPWORDS = {
    "a",
    "ai",
    "au",
    "aux",
    "avec",
    "bon",
    "bonjour",
    "ça",
    "ca",
    "ce",
    "ces",
    "cette",
    "comme",
    "créer",
    "creer",
    "dans",
    "de",
    "des",
    "du",
    "elle",
    "en",
    "et",
    "est",
    "faire",
    "fais",
    "fait",
    "faut",
    "il",
    "je",
    "la",
    "le",
    "les",
    "leur",
    "lancer",
    "lance",
    "ma",
    "mais",
    "me",
    "mes",
    "moi",
    "mon",
    "ne",
    "nexora",
    "nos",
    "notre",
    "nous",
    "on",
    "ou",
    "par",
    "pas",
    "pour",
    "préparer",
    "preparer",
    "prépare",
    "prepare",
    "projet",
    "que",
    "quel",
    "quelle",
    "qui",
    "quoi",
    "sa",
    "sans",
    "se",
    "ses",
    "si",
    "son",
    "sur",
    "te",
    "tes",
    "ton",
    "tout",
    "tous",
    "truc",
    "tu",
    "un",
    "une",
    "votre",
    "vous",
    "the",
    "and",
    "for",
    "with",
    "create",
    "make",
    "build",
    "help",
}

_AMBIGUOUS_PHRASES = (
    "truc",
    "machin",
    "bidule",
    "quelque chose",
    "n'importe quoi",
    "comme avant",
    "comme l'autre fois",
    "comme d'habitude",
    "tu sais quoi",
    "on verra",
    "je ne sais pas",
    "peut-être",
    "peut etre",
    "ou alors",
    "à voir",
    "a voir",
    "something",
    "whatever",
    "stuff",
)

_CONSTRAINT_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "Priorité / délai serré",
        ("urgent", "asap", "immédiat", "demain", "48h", "deadline", "délai"),
    ),
    (
        "Exigence de sécurité et contrôle d'accès",
        (
            "sécur",
            "auth",
            "jwt",
            "oauth",
            "rgpd",
            "gdpr",
            "strict",
            "sandbox",
            "permission",
            "owasp",
        ),
    ),
    (
        "Validation / maîtrise budgétaire",
        ("budget", "coût", "cout", "gratuit", "payant", "euro", "€", "$", "quota"),
    ),
    (
        "Qualité et tests automatisés exigés",
        ("test", "pytest", "vitest", "playwright", "qa", "vérifi", "ci/cd"),
    ),
    (
        "Cible B2B / audience spécifique",
        (
            "b2b",
            "b2c",
            "client",
            "entreprise",
            "francophone",
            "linkedin",
            "youtube",
            "tiktok",
            "shorts",
            "instagram",
        ),
    ),
    (
        "Respect de l'architecture et gouvernance NEXORA",
        ("fastapi", "next.js", "nextjs", "react", "postgresql", "docker", "api", "rest"),
    ),
]

_SENSITIVE_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "Dépense ou engagement financier potentiel",
        ("budget", "payant", "achat", "factur", "abonnement", "publicité payante", "ads"),
    ),
    (
        "Publication ou communication externe publique",
        (
            "publier",
            "publication",
            "campagne",
            "post",
            "communiqué",
            "diffusion",
            "linkedin",
            "instagram",
            "tiktok",
            "youtube",
        ),
    ),
    (
        "Envoi externe ou prospection directe",
        ("envoyer", "email", "cold email", "prospection", "contrat", "devis"),
    ),
    (
        "Déploiement ou modification d'infrastructure sensible",
        ("déployer", "deploy", "production", "dns", "domaine", "serveur"),
    ),
]


@dataclass(frozen=True)
class _DomainSpec:
    slug: str
    lead_slug: str
    title_prefix: str
    keywords: tuple[str, ...]
    competency_keywords: dict[str, tuple[str, ...]]
    default_competencies: list[str]
    deliverables: list[str]
    subtasks: list[tuple[str, str, list[str]]]


_DOMAIN_SPECS: dict[str, _DomainSpec] = {
    "development": _DomainSpec(
        slug="development",
        lead_slug="moussa",
        title_prefix="Architecture & Développement",
        keywords=(
            "app",
            "application",
            "web",
            "site",
            "api",
            "rest",
            "graphql",
            "backend",
            "frontend",
            "mobile",
            "flutter",
            "react",
            "next",
            "fastapi",
            "python",
            "typescript",
            "base de données",
            "postgresql",
            "docker",
            "code",
            "logiciel",
            "plateforme",
            "saas",
            "bug",
            "architecture",
            "authentification",
            "jwt",
            "tests",
        ),
        competency_keywords={
            "backend_api": ("api", "rest", "graphql", "backend", "fastapi", "postgresql", "jwt"),
            "frontend_web": ("web", "frontend", "next", "react", "ui", "ux", "dashboard", "site"),
            "mobile_app": ("mobile", "android", "ios", "flutter", "react native", "expo"),
            "security_qa": ("sécur", "auth", "jwt", "test", "playwright", "owasp", "audit"),
            "devops_docker": ("docker", "ci/cd", "déploiement", "infra"),
        },
        default_competencies=["backend_api", "frontend_web", "security_qa"],
        deliverables=[
            "Spécification technique et contrats d'API",
            "Implémentation applicative validée",
            "Suite de tests automatisés et rapport de qualité",
        ],
        subtasks=[
            (
                "Cadrage technique, modèle de données et contrats d'API",
                "Définir l'architecture cible, les schémas et les exigences de sécurité.",
                ["Spécification d'architecture et schémas validés"],
            ),
            (
                "Implémentation applicative et suite de tests automatisés",
                "Développer les modules attendus et prouver la conformité via tests.",
                ["Code livré avec tests automatisés passants"],
            ),
        ],
    ),
    "audiovisual": _DomainSpec(
        slug="audiovisual",
        lead_slug="fatou",
        title_prefix="Production Audiovisuelle & Design",
        keywords=(
            "vidéo",
            "video",
            "montage",
            "motion",
            "reel",
            "tiktok",
            "short",
            "youtube",
            "teaser",
            "spot",
            "pub",
            "publicitaire",
            "logo",
            "identité visuelle",
            "identite visuelle",
            "branding",
            "charte",
            "visuel",
            "miniature",
            "audio",
            "design sonore",
            "mixage",
            "bande-son",
            "storyboard",
            "3d",
            "blender",
            "ffmpeg",
        ),
        competency_keywords={
            "video_editing": (
                "vidéo", "video", "montage", "reel", "short", "youtube", "ffmpeg", "teaser"
            ),
            "motion_design": (
                "motion", "animation", "after effects", "storyboard", "2d", "3d", "blender"
            ),
            "sound_color": ("audio", "mixage", "design sonore", "bande-son", "color", "étalonnage"),
            "brand_logo": ("logo", "branding", "identité", "identite", "charte", "svg", "visuel"),
        },
        default_competencies=["video_editing", "motion_design", "brand_logo"],
        deliverables=[
            "Storyboard / direction artistique validée",
            "Montage et livrables médias exportés aux formats cibles",
        ],
        subtasks=[
            (
                "Script visuel, storyboard et direction artistique",
                "Structurer le récit visuel, la charte et les formats de sortie.",
                ["Storyboard et brief visuel validés"],
            ),
            (
                "Montage, habillage motion et contrôle qualité export",
                "Produire le montage, le mixage audio et vérifier les rendus finaux.",
                ["Livrables audiovisuels prêts pour validation"],
            ),
        ],
    ),
    "social-media": _DomainSpec(
        slug="social-media",
        lead_slug="aminata",
        title_prefix="Stratégie Éditoriale & Réseaux Sociaux",
        keywords=(
            "social",
            "réseaux",
            "reseaux",
            "linkedin",
            "instagram",
            "facebook",
            "x.com",
            "réseau x",
            "twitter",
            "tiktok",
            "post",
            "campagne",
            "éditorial",
            "editorial",
            "contenu",
            "community",
            "publication",
            "audience",
            "calendrier",
            "acquisition",
            "communication",
        ),
        competency_keywords={
            "editorial_strategy": (
                "éditorial", "editorial", "calendrier", "stratégie", "communication", "contenu"
            ),
            "social_campaigns": (
                "linkedin", "instagram", "tiktok", "campagne", "post", "publication", "audience"
            ),
        },
        default_competencies=["editorial_strategy", "social_campaigns"],
        deliverables=[
            "Plan éditorial et calendrier de publication",
            "Copies de posts adaptées par canal (prêtes pour validation CEO)",
        ],
        subtasks=[
            (
                "Positionnement éditorial et calendrier de diffusion",
                "Définir les angles, formats, fréquences et messages clés par canal.",
                ["Calendrier éditorial structuré"],
            ),
            (
                "Rédaction des publications et préparation de diffusion",
                "Préparer les textes, accroches et checklist de publication sous validation CEO.",
                ["Pack de publications prêt pour validation CEO"],
            ),
        ],
    ),
    "opportunities": _DomainSpec(
        slug="opportunities",
        lead_slug="cheikh",
        title_prefix="Opportunités Commerciales & Prospection",
        keywords=(
            "opportunité",
            "opportunite",
            "prospect",
            "prospection",
            "vente",
            "commercial",
            "offre",
            "pricing",
            "tarif",
            "partenariat",
            "devis",
            "marché",
            "marche",
            "business",
            "lead",
            "pipeline",
            "concurrence",
            "benchmark",
        ),
        competency_keywords={
            "market_offer": (
                "offre", "pricing", "tarif", "marché", "marche", "concurrence", "benchmark"
            ),
            "lead_pipeline": (
                "prospect", "prospection", "lead", "pipeline", "partenariat", "commercial", "vente"
            ),
        },
        default_competencies=["market_offer", "lead_pipeline"],
        deliverables=[
            "Analyse d'opportunités / benchmark et segmentation cible",
            "Argumentaire commercial et plan de prospection qualifié",
        ],
        subtasks=[
            (
                "Qualification des cibles, benchmark et proposition de valeur",
                "Cartographier les segments prioritaires, l'offre et les objections.",
                ["Matrice de cibles et proposition de valeur"],
            ),
            (
                "Séquence d'approche commerciale et suivi pipeline",
                "Préparer les supports d'approche soumis à validation CEO avant envoi externe.",
                ["Plan de prospection et modèles validables par le CEO"],
            ),
        ],
    ),
}

_DOMAIN_ORDER = ("development", "audiovisual", "social-media", "opportunities")


def _tokenize_meaningful(text: str) -> list[str]:
    raw_tokens = re.findall(r"[a-zA-ZÀ-ÿ0-9_-]{2,}", text.lower())
    return [tok for tok in raw_tokens if tok not in _STOPWORDS and not tok.isdigit()]


def _contains_keyword(text_lower: str, kw: str) -> bool:
    """Match keywords with word-boundary awareness so 'post' does not match 'postgresql'."""
    if not kw.isalnum():
        return bool(
            re.search(rf"(?<![a-zA-ZÀ-ÿ0-9]){re.escape(kw)}(?![a-zA-ZÀ-ÿ0-9])", text_lower)
        )
    if len(kw) <= 4:
        return bool(
            re.search(rf"(?<![a-zA-ZÀ-ÿ0-9]){re.escape(kw)}s?(?![a-zA-ZÀ-ÿ0-9])", text_lower)
        )
    return bool(re.search(rf"(?<![a-zA-ZÀ-ÿ0-9]){re.escape(kw)}", text_lower))


def assess_ceo_request(
    ceo_message: str,
) -> tuple[Literal["valid", "ambiguous", "incomplete"], float, list[str], list[str]]:
    """Classify a CEO request as valid, ambiguous, or incomplete with rationale."""
    text = ceo_message.strip()
    lower = text.lower()
    meaningful = _tokenize_meaningful(text)

    matched_domains = [
        slug
        for slug in _DOMAIN_ORDER
        if any(_contains_keyword(lower, kw) for kw in _DOMAIN_SPECS[slug].keywords)
    ]

    ambiguous_hits = [phrase for phrase in _AMBIGUOUS_PHRASES if phrase in lower]
    hedging_hits = sum(
        1
        for marker in (
            "peut-être",
            "ou bien",
            "ou alors",
            "à voir",
            "je sais pas",
            "éventuellement",
        )
        if marker in lower
    )

    missing: list[str] = []
    questions: list[str] = []

    if (
        ambiguous_hits
        or hedging_hits >= 2
        or ("?" in text and len(meaningful) < 6 and not matched_domains)
    ):
        missing.append("Objectif opérationnel ambigu ou formulations imprécises détectées.")
        questions.extend(
            [
                "Quel livrable concret souhaitez-vous obtenir en priorité ?",
                (
                    "Quels départements doivent intervenir "
                    "(Development, Audiovisual, Social Media, Opportunities) ?"
                ),
                "Quelles contraintes de délai, qualité ou périmètre s'appliquent ?",
            ]
        )
        return "ambiguous", 0.35, missing, questions

    if len(meaningful) < 4 or (not matched_domains and len(meaningful) < 6):
        if not matched_domains:
            missing.append(
                "Aucun domaine métier explicite "
                "(technique, audiovisuel, social media ou opportunités)."
            )
        missing.append(
            "Précisions insuffisantes sur l'objectif, le livrable et les critères."
        )
        questions.extend(
            [
                "Quel est le résultat mesurable attendu à l'issue de la mission ?",
                "Quelle est l'audience ou la cible technique visée ?",
                "Y a-t-il une échéance ou des contraintes de sécurité/budget particulières ?",
            ]
        )
        return "incomplete", 0.4, missing, questions

    if len(matched_domains) >= 1 and len(meaningful) < 5:
        missing.append(
            "Contexte trop court pour décomposer fidèlement les tâches et critères."
        )
        questions.extend(
            [
                (
                    "Pouvez-vous préciser le périmètre et les livrables attendus "
                    f"pour {', '.join(matched_domains)} ?"
                ),
                (
                    "Quelle priorité et quelles contraintes techniques ou "
                    "éditoriales devons-nous retenir ?"
                ),
            ]
        )
        return "incomplete", 0.45, missing, questions

    if not any(
        kw in lower
        for kw in (
            "b2b",
            "b2c",
            "client",
            "interne",
            "externe",
            "public",
            "utilisateur",
            "api",
            "web",
            "mobile",
        )
    ):
        missing.append("Public cible ou contexte utilisateur non précisé.")
    if not any(
        kw in lower
        for kw in (
            "urgent",
            "priorit",
            "semaine",
            "jour",
            "échéance",
            "deadline",
            "q1",
            "q2",
            "q3",
            "q4",
        )
    ):
        missing.append("Priorité explicite ou échéance non précisée (valeur par défaut appliquée).")

    confidence = min(
        0.95, 0.72 + 0.04 * len(matched_domains) + (0.08 if len(meaningful) >= 10 else 0.0)
    )
    return "valid", round(confidence, 2), missing, questions


def _validate_plan_dag(missions: list[PlannedMissionDraft]) -> None:
    """Validate global hierarchical DAG across top-level missions and per-parent subtasks."""
    mission_by_idx = {m.ref_index: m for m in missions}
    if len(mission_by_idx) != len(missions):
        raise ValueError("Duplicate ref_index values in planned mission drafts.")

    type GraphNode = tuple[str, ...]
    edges: dict[GraphNode, list[GraphNode]] = {}

    for m in missions:
        m_node: GraphNode = ("M", str(m.ref_index))
        edges[m_node] = []
        if m.depends_on_mission_indices:
            raise ValueError(
                f"Top-level mission {m.ref_index} must use depends_on_indices, "
                "not depends_on_mission_indices."
            )
        for dep in m.depends_on_indices:
            if dep not in mission_by_idx:
                raise ValueError(f"Mission {m.ref_index} depends on unknown ref_index {dep}.")
            if dep == m.ref_index:
                raise ValueError(f"Mission {m.ref_index} cannot depend on itself.")
            edges[m_node].append(("M", str(dep)))

        sub_by_idx = {s.ref_index: s for s in m.subtasks}
        if len(sub_by_idx) != len(m.subtasks):
            raise ValueError(
                f"Duplicate subtask ref_index values inside parent mission {m.ref_index}."
            )
        for sub in m.subtasks:
            s_node: GraphNode = ("S", str(m.ref_index), str(sub.ref_index))
            edges[s_node] = []
            # Logical containment: parent mission completion presupposes its subtasks
            edges[m_node].append(s_node)
            for s_dep in sub.depends_on_indices:
                if s_dep not in sub_by_idx:
                    raise ValueError(
                        f"Subtask {sub.ref_index} (mission {m.ref_index}) depends on unknown "
                        f"sibling ref_index {s_dep}."
                    )
                if s_dep == sub.ref_index:
                    raise ValueError(
                        f"Subtask {sub.ref_index} (mission {m.ref_index}) cannot depend on itself."
                    )
                edges[s_node].append(("S", str(m.ref_index), str(s_dep)))
            for m_dep in sub.depends_on_mission_indices:
                if m_dep not in mission_by_idx:
                    raise ValueError(
                        f"Subtask {sub.ref_index} (mission {m.ref_index}) depends on unknown "
                        f"mission ref_index {m_dep}."
                    )
                if m_dep == m.ref_index:
                    raise ValueError(
                        f"Subtask {sub.ref_index} cannot depend on its own parent mission "
                        f"{m.ref_index}."
                    )
                edges[s_node].append(("M", str(m_dep)))

    visiting: set[GraphNode] = set()
    visited: set[GraphNode] = set()

    def dfs(node: GraphNode) -> None:
        if node in visiting:
            raise ValueError("Dependency cycle detected in Awa mission plan.")
        if node in visited:
            return
        visiting.add(node)
        for dep in edges.get(node, ()):
            dfs(dep)
        visiting.remove(node)
        visited.add(node)

    for node in edges:
        dfs(node)


def topological_order_drafts(
    missions: list[PlannedMissionDraft], *, validate: bool = True
) -> list[PlannedMissionDraft]:
    """Return mission or sibling-subtask drafts ordered so dependencies precede dependents."""
    if validate:
        _validate_plan_dag(missions)
    by_idx = {m.ref_index: m for m in missions}
    visited: set[int] = set()
    ordered: list[PlannedMissionDraft] = []

    def visit(idx: int) -> None:
        if idx in visited:
            return
        for dep in by_idx[idx].depends_on_indices:
            if dep in by_idx:
                visit(dep)
        visited.add(idx)
        ordered.append(by_idx[idx])

    for m in missions:
        visit(m.ref_index)
    return ordered


def select_approved_skills_for_domain(
    *,
    domain_slug: str,
    request_lower: str,
    competencies: list[str],
    approved_skills: list[ApprovedSkillCandidate],
    max_skills: int = 3,
) -> tuple[list[SelectedApprovedSkillRef], list[str]]:
    """Select ONLY verified APPROVED skills matching the domain/request; report gaps honestly."""
    verified = [
        s
        for s in approved_skills
        if s.status == "APPROVED" and not s.source_modified_detected
    ]
    if not verified:
        return [], [f"Aucun skill APPROVED disponible dans le Skill Manager pour {domain_slug}."]

    request_tokens = set(_tokenize_meaningful(request_lower))
    comp_tokens = {
        part
        for comp in competencies
        for part in comp.lower().replace("-", "_").split("_")
        if len(part) >= 2 and part not in _STOPWORDS
    }

    scored: list[tuple[int, ApprovedSkillCandidate, str]] = []
    for skill in verified:
        domain_match = (
            skill.domain == domain_slug
            or domain_slug in skill.compatible_departments
            or skill.domain == "transverse"
        )
        if not domain_match:
            continue

        haystack = " ".join(
            [
                skill.slug.lower(),
                skill.name.lower(),
                skill.description.lower(),
                skill.category.lower(),
                " ".join(t.lower() for t in skill.tags),
            ]
        )
        token_hits = [
            tok for tok in (request_tokens | comp_tokens) if _contains_keyword(haystack, tok)
        ]
        relevance = 0
        if skill.domain == domain_slug:
            relevance += 30
        elif domain_slug in skill.compatible_departments:
            relevance += 20
        elif skill.domain == "transverse":
            relevance += 8
        relevance += min(40, len(token_hits) * 10)
        relevance += int(skill.score_total * 0.25)

        if skill.domain == "transverse" and not token_hits:
            continue

        reason = (
            f"Domaine '{skill.domain}' compatible ({domain_slug})"
            + (f", mots-clés : {', '.join(sorted(token_hits)[:4])}" if token_hits else "")
            + f", score Skill Manager {skill.score_total}/100."
        )
        scored.append((relevance, skill, reason))

    if not scored:
        comps_label = ", ".join(competencies)
        return [], [
            f"Aucun skill APPROVED pertinent trouvé pour {domain_slug} ({comps_label})."
        ]

    scored.sort(key=lambda item: (item[0], item[1].score_total, item[1].slug), reverse=True)
    selected = [
        SelectedApprovedSkillRef(
            skill_id=skill.skill_id,
            slug=skill.slug,
            name=skill.name,
            domain=skill.domain,
            category=skill.category,
            score_total=skill.score_total,
            sha256_digest=skill.sha256_digest,
            selection_reason=reason,
        )
        for _rel, skill, reason in scored[:max_skills]
    ]
    return selected, []


class AwaIntelligentPlanner(PlannerPort):
    """Phase 4.3 structured analysis & planning engine for Awa (strict governance)."""

    async def analyze_request(
        self,
        *,
        ceo_message: str,
        conversation_context: str = "",
        approved_skills: list[ApprovedSkillCandidate] | None = None,
    ) -> AwaAnalysisResult:
        text = ceo_message.strip()
        lower = text.lower()
        skills_pool = list(approved_skills or [])

        assessment, confidence, missing, questions = assess_ceo_request(text)

        constraints = [
            label
            for label, kws in _CONSTRAINT_RULES
            if any(_contains_keyword(lower, kw) for kw in kws)
        ]
        sensitive = [
            label
            for label, kws in _SENSITIVE_RULES
            if any(_contains_keyword(lower, kw) for kw in kws)
        ]
        priority: Literal["low", "normal", "high", "urgent"] = (
            "urgent"
            if any(k in lower for k in ("urgent", "critique", "immédiat", "asap"))
            else "high"
            if any(k in lower for k in ("prioritaire", "priorité élevée", "important"))
            else "normal"
        )

        if assessment != "valid":
            status_label = "demande ambiguë" if assessment == "ambiguous" else "demande incomplète"
            summary = (
                f"Analyse d'Awa : {status_label} (confiance {int(confidence * 100)}%). "
                "Aucune mission n'a été pré-validée afin d'éviter un cadrage approximatif.\n\n"
                "Éléments manquants : " + " ".join(missing) + "\n\n"
                "Questions au CEO :\n- " + "\n- ".join(questions)
            )
            return AwaAnalysisResult(
                planner_mode="structured_planner",
                ai_gateway_connected=False,
                request_assessment=assessment,
                confidence_score=confidence,
                detected_intent=f"clarification_required:{assessment}",
                summary_reply=summary,
                targeted_departments=[],
                objectives=[],
                constraints=constraints,
                deliverables=[],
                missing_information=missing,
                clarification_questions=questions,
                sensitive_actions_detected=sensitive,
                required_competencies=[],
                selected_approved_skills=[],
                skill_gaps=[],
                overall_complexity="low",
                runtime_used=None,
                tool_permission_policy="strict",
                auto_execution_enabled=False,
                proposed_missions=[],
                dispatched=False,
            )

        # Extract objectives cleanly from clauses
        raw_clauses = [
            c.strip(" .;\n")
            for c in re.split(r"[.;\n]+|\bpuis\b|\bensuite\b", text)
            if len(c.strip(" .;\n")) >= 6
        ]
        objectives = raw_clauses[:6] or [text[:240]]

        targeted = [
            slug
            for slug in _DOMAIN_ORDER
            if any(_contains_keyword(lower, kw) for kw in _DOMAIN_SPECS[slug].keywords)
        ]
        if not targeted:
            targeted = ["management"]

        missions: list[PlannedMissionDraft] = []
        all_competencies: list[str] = []
        all_deliverables: list[str] = []
        all_selected_skills: list[SelectedApprovedSkillRef] = []
        seen_skill_ids: set[uuid.UUID] = set()
        all_gaps: list[str] = []

        idx_by_dept: dict[str, int] = {}
        ref_idx = 0

        for dept_slug in targeted:
            if dept_slug == "management":
                competencies = ["coordination_transverse", "governance_planning"]
                selected_skills, gaps = select_approved_skills_for_domain(
                    domain_slug="transverse",
                    request_lower=lower,
                    competencies=competencies,
                    approved_skills=skills_pool,
                )
                deliverables = ["Brief de cadrage transversal et plan d'arbitrage CEO"]
                all_competencies.extend(competencies)
                all_deliverables.extend(deliverables)
                all_gaps.extend(gaps)
                for sk in selected_skills:
                    if sk.skill_id not in seen_skill_ids:
                        seen_skill_ids.add(sk.skill_id)
                        all_selected_skills.append(sk)

                missions.append(
                    PlannedMissionDraft(
                        ref_index=ref_idx,
                        title="Cadrage transversal et coordination NEXORA",
                        description=f"Analyse et organisation de la demande : {text}",
                        objective=objectives[0],
                        department_slug="management",
                        assigned_agent_slug="awa",
                        priority=priority,
                        expected_result="Plan transversal structuré soumis à validation du CEO.",
                        expected_deliverables=deliverables,
                        acceptance_criteria=["Périmètre et responsabilités validés par le CEO"],
                        requires_ceo_approval=bool(sensitive),
                        approval_reason=sensitive[0] if sensitive else None,
                        depends_on_indices=[],
                        subtasks=[],
                        complexity="medium",
                        estimated_effort="0.5j",
                        required_competencies=competencies,
                        selected_skills=selected_skills,
                        constraints=constraints,
                    )
                )
                idx_by_dept[dept_slug] = ref_idx
                ref_idx += 1
                continue

            spec = _DOMAIN_SPECS[dept_slug]
            matched_comps = [
                comp
                for comp, kws in spec.competency_keywords.items()
                if any(_contains_keyword(lower, kw) for kw in kws)
            ] or list(spec.default_competencies)

            selected_skills, gaps = select_approved_skills_for_domain(
                domain_slug=dept_slug,
                request_lower=lower,
                competencies=matched_comps,
                approved_skills=skills_pool,
            )
            all_competencies.extend(c for c in matched_comps if c not in all_competencies)
            all_deliverables.extend(d for d in spec.deliverables if d not in all_deliverables)
            all_gaps.extend(g for g in gaps if g not in all_gaps)
            for sk in selected_skills:
                if sk.skill_id not in seen_skill_ids:
                    seen_skill_ids.add(sk.skill_id)
                    all_selected_skills.append(sk)

            deps: list[int] = []
            if dept_slug == "audiovisual" and "development" in idx_by_dept:
                deps.append(idx_by_dept["development"])
            elif dept_slug == "social-media":
                if "audiovisual" in idx_by_dept:
                    deps.append(idx_by_dept["audiovisual"])
                elif "development" in idx_by_dept:
                    deps.append(idx_by_dept["development"])
            elif dept_slug == "opportunities":
                for upstream in ("development", "audiovisual", "social-media"):
                    if upstream in idx_by_dept:
                        deps.append(idx_by_dept[upstream])
                        break

            requires_approval = bool(
                sensitive
                or dept_slug in {"social-media", "opportunities"}
            )
            approval_reason = (
                sensitive[0]
                if sensitive
                else (
                    "Validation CEO requise avant diffusion ou engagement externe."
                    if dept_slug in {"social-media", "opportunities"}
                    else None
                )
            )

            subtask_drafts: list[PlannedMissionDraft] = []
            for sub_i, (sub_title, sub_obj, sub_delivs) in enumerate(spec.subtasks):
                subtask_drafts.append(
                    PlannedMissionDraft(
                        ref_index=sub_i,
                        title=sub_title,
                        description=f"Sous-tâche rattachée au département {dept_slug}.",
                        objective=sub_obj,
                        department_slug=dept_slug,  # type: ignore[arg-type]
                        assigned_agent_slug=spec.lead_slug,  # type: ignore[arg-type]
                        priority=priority,
                        expected_result=sub_delivs[0],
                        expected_deliverables=sub_delivs,
                        acceptance_criteria=[f"Revue interne par {spec.lead_slug.capitalize()}"],
                        requires_ceo_approval=False,
                        depends_on_indices=[],
                        subtasks=[],
                        complexity="medium",
                        estimated_effort="0.5-1j",
                        required_competencies=matched_comps,
                        selected_skills=selected_skills[:2],
                        constraints=constraints,
                    )
                )

            dept_complexity: Literal["low", "medium", "high", "critical"] = (
                "high"
                if (len(matched_comps) >= 3 or len(constraints) >= 2 or requires_approval and deps)
                else "medium"
            )
            effort = "1-3j" if dept_complexity == "high" else "0.5-1j"

            missions.append(
                PlannedMissionDraft(
                    ref_index=ref_idx,
                    title=f"{spec.title_prefix} — {spec.lead_slug.capitalize()}",
                    description=f"Mission coordonnée par Awa pour {dept_slug}. Contexte : {text}",
                    objective=f"Livrer les résultats attendus pour {dept_slug} selon le brief CEO.",
                    department_slug=dept_slug,  # type: ignore[arg-type]
                    assigned_agent_slug=spec.lead_slug,  # type: ignore[arg-type]
                    priority=priority,
                    expected_result=f"Livrables {dept_slug} vérifiés et synthétisés pour Awa.",
                    expected_deliverables=list(spec.deliverables),
                    acceptance_criteria=[
                        "Conformité aux objectifs et contraintes du CEO",
                        "Exécution future uniquement avec skills APPROVED et toolPermission=strict",
                    ],
                    requires_ceo_approval=requires_approval,
                    approval_reason=approval_reason,
                    depends_on_indices=deps,
                    subtasks=subtask_drafts,
                    complexity=dept_complexity,
                    estimated_effort=effort,
                    required_competencies=matched_comps,
                    selected_skills=selected_skills,
                    constraints=constraints,
                )
            )
            idx_by_dept[dept_slug] = ref_idx
            ref_idx += 1

        _validate_plan_dag(missions)

        overall_complexity: Literal["low", "medium", "high", "critical"] = (
            "critical"
            if len(missions) >= 4
            else "high"
            if (len(missions) >= 2 or len(constraints) >= 3 or len(sensitive) >= 2)
            else "medium"
        )

        lead_labels = ", ".join(
            f"{d} ({DEPARTMENT_LEAD_MAP[d].capitalize()})" for d in targeted
        )
        summary_parts = [
            (
                f"Analyse structurée d'Awa (confiance {int(confidence * 100)}%, "
                f"complexité {overall_complexity}) : {lead_labels}."
            ),
            (
                f"Plan généré : {len(missions)} mission(s) principale(s), "
                f"{sum(len(m.subtasks) for m in missions)} sous-tâche(s), "
                f"{len(all_selected_skills)} skill(s) APPROVED sélectionné(s)."
            ),
            (
                "Gouvernance Phase 4.3 : validation du CEO requise avant création des "
                "missions ; aucune exécution automatique activée."
            ),
        ]
        if all_gaps:
            summary_parts.append("Alertes compétences : " + " | ".join(all_gaps))
        if conversation_context:
            summary_parts.append("Contexte historique pris en compte.")

        return AwaAnalysisResult(
            planner_mode="structured_planner",
            ai_gateway_connected=False,
            request_assessment="valid",
            confidence_score=confidence,
            detected_intent=f"awa_plan:{'+'.join(targeted)}",
            summary_reply="\n\n".join(summary_parts),
            targeted_departments=targeted,
            objectives=objectives,
            constraints=constraints,
            deliverables=all_deliverables,
            missing_information=missing,
            clarification_questions=questions,
            sensitive_actions_detected=sensitive,
            required_competencies=all_competencies,
            selected_approved_skills=all_selected_skills,
            skill_gaps=all_gaps,
            overall_complexity=overall_complexity,
            runtime_used=None,
            tool_permission_policy="strict",
            auto_execution_enabled=False,
            proposed_missions=missions,
            dispatched=False,
        )
