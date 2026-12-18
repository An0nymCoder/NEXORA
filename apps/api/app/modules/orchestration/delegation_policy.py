from __future__ import annotations

from app.database.models.agent import Agent
from app.database.models.department import Department

# Correspondance hiérarchique officielle : Awa -> 4 responsables opérationnels (+ management)
DEPARTMENT_LEAD_MAP: dict[str, str] = {
    "management": "awa",
    "development": "moussa",
    "audiovisual": "fatou",
    "social-media": "aminata",
    "opportunities": "cheikh",
}


def validate_delegation_target(
    *,
    department: Department,
    target_agent: Agent,
    delegating_agent: Agent | None = None,
) -> tuple[bool, str | None]:
    """Enforce Phase 3 hierarchical delegation and governance locks."""
    if target_agent.phase != 1 or not target_agent.is_enabled:
        return (
            False,
            f"Délégation interdite : l'agent '{target_agent.slug}' (Phase {target_agent.phase}) "
            "est désactivé en Phase 3.",
        )

    if not target_agent.is_lead:
        return (
            False,
            f"Délégation interdite : '{target_agent.slug}' n'est pas un responsable habilité.",
        )

    if target_agent.department_id != department.id:
        return (
            False,
            f"Incohérence hiérarchique : '{target_agent.slug}' n'appartient pas au "
            f"département '{department.slug}'.",
        )

    expected_lead_slug = DEPARTMENT_LEAD_MAP.get(department.slug)
    if expected_lead_slug and target_agent.slug != expected_lead_slug:
        return (
            False,
            f"Le responsable attendu pour '{department.slug}' est '{expected_lead_slug}'.",
        )

    if delegating_agent is not None and delegating_agent.slug != "awa":
        return (
            False,
            "Seule la Secrétaire Générale (Awa) peut initier une délégation transversale.",
        )

    return True, None
