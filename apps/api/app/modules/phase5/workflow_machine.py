from __future__ import annotations

from app.modules.phase5.constants import (
    ALLOWED_PREPARATION_TRANSITIONS,
    EXECUTION_TASK_STATUSES,
    PHASE5_TASK_STATUSES,
)


def validate_preparation_transition(
    *, current_status: str, target_status: str
) -> tuple[bool, str | None]:
    """Validate explicit Phase 5 preparation transitions.

    Execution states (IN_PROGRESS, COMPLETED, FAILED) can never be targeted by Phase 5.
    """
    if target_status not in PHASE5_TASK_STATUSES:
        return False, f"Statut cible invalide : '{target_status}'."

    if target_status in EXECUTION_TASK_STATUSES:
        return (
            False,
            "Transition interdite en Phase 5 : les états d'exécution réelle "
            f"('{target_status}') ne peuvent pas être déclenchés.",
        )

    if current_status == target_status:
        return False, f"La tâche est déjà au statut '{current_status}'."

    allowed = ALLOWED_PREPARATION_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        return (
            False,
            f"Transition de préparation interdite : '{current_status}' -> '{target_status}'.",
        )
    return True, None


def validate_ready_conditions(
    *,
    target_status: str,
    unmet_dependency_ids: list[str],
) -> tuple[bool, str | None]:
    """Prevent premature unblocking: READY requires every dependency completed."""
    if target_status == "READY" and unmet_dependency_ids:
        return (
            False,
            "Déblocage prématuré empêché : "
            f"{len(unmet_dependency_ids)} dépendance(s) non terminée(s).",
        )
    return True, None
