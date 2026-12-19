from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.modules.skills.analyzer import StaticAnalysisResult

SCORE_WEIGHTS = {
    "domain": 20.0,
    "utility": 20.0,
    "documentation": 20.0,
    "compatibility": 15.0,
    "risk": 15.0,  # +15 low, +8 medium, -15 high, -35 critical
    "confidence": 10.0,
}

SAFETY_DISCLAIMER = (
    "Un score automatique ne garantit jamais la sécurité ; "
    "l'approbation humaine explicite du CEO reste obligatoire."
)


@dataclass(frozen=True)
class ScoreResult:
    total: float
    breakdown: dict[str, Any]


def score_skill(
    *,
    slug: str,
    domain: str,
    description: str,
    raw_skill_md: str,
    sources_json: list[dict[str, Any]],
    analysis: StaticAnalysisResult,
    compatible_departments: list[str],
) -> ScoreResult:
    """Compute a transparent weighted skill score with explicit safety caveats."""
    # 1. Domain score (0-20)
    domain_score = 20.0 if domain in {"development", "audiovisual", "transverse"} else 14.0

    # 2. Utility score based on real structural sections in SKILL.md (0-20)
    lower_md = raw_skill_md.lower()
    section_markers = (
        ("purpose" in lower_md or "périmètre" in lower_md or "objectif" in lower_md),
        ("trigger" in lower_md or "when to use" in lower_md or "input" in lower_md),
        ("output" in lower_md or "response format" in lower_md or "workflow" in lower_md),
        ("criteria" in lower_md or "rules" in lower_md or "guidelines" in lower_md),
    )
    utility_score = 5.0 * sum(1 for matched in section_markers if matched)

    # 3. Documentation quality score (0-20)
    doc_score = 0.0
    if len(description) >= 30:
        doc_score += 8.0
    elif description:
        doc_score += 4.0
    if len(raw_skill_md.splitlines()) >= 40:
        doc_score += 7.0
    elif len(raw_skill_md.splitlines()) >= 15:
        doc_score += 4.0
    if sources_json:
        doc_score += 5.0

    # 4. Compatibility score (0-15)
    compat_score = 0.0
    if slug.endswith("_agy"):
        compat_score += 9.0
    if compatible_departments:
        compat_score += 6.0

    # 5. Risk adjustment (-35 to +15)
    risk_map = {
        "low": 15.0,
        "medium": 8.0,
        "high": -15.0,
        "critical": -35.0,
    }
    risk_score = risk_map.get(analysis.risk_level, 0.0)

    # 6. Confidence score (0-10)
    confidence_score = 4.0
    if sources_json:
        confidence_score += 4.0
    if not analysis.prompt_injection_signals and not analysis.exfiltration_signals:
        confidence_score += 2.0

    raw_total = (
        domain_score
        + utility_score
        + doc_score
        + compat_score
        + risk_score
        + confidence_score
    )
    total = round(max(0.0, min(100.0, raw_total)), 2)

    rationale = (
        f"Domaine={domain_score}/20, Utilité={utility_score}/20, Doc={doc_score}/20, "
        f"Compatibilité={compat_score}/15, Risque({analysis.risk_level})={risk_score:+g}, "
        f"Confiance={confidence_score}/10."
    )

    return ScoreResult(
        total=total,
        breakdown={
            "domain_score": domain_score,
            "utility_score": utility_score,
            "documentation_score": doc_score,
            "compatibility_score": compat_score,
            "risk_score": risk_score,
            "confidence_score": confidence_score,
            "weights": SCORE_WEIGHTS,
            "rationale": rationale,
            "safety_disclaimer": SAFETY_DISCLAIMER,
        },
    )
