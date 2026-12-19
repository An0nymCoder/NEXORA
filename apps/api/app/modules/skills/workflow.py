from __future__ import annotations

ALL_SKILL_STATUSES: tuple[str, ...] = (
    "DISCOVERED",
    "QUARANTINED",
    "PENDING_REVIEW",
    "APPROVED",
    "REJECTED",
    "DISABLED",
)

ALLOWED_SKILL_TRANSITIONS: dict[str, set[str]] = {
    "DISCOVERED": {"QUARANTINED", "REJECTED", "DISABLED"},
    "QUARANTINED": {"PENDING_REVIEW", "REJECTED", "DISABLED"},
    "PENDING_REVIEW": {"APPROVED", "REJECTED", "DISABLED"},
    "APPROVED": {"DISABLED", "PENDING_REVIEW", "REJECTED"},
    "REJECTED": {"PENDING_REVIEW", "DISABLED"},
    "DISABLED": {"PENDING_REVIEW", "APPROVED", "REJECTED"},
}

CEO_ONLY_TARGET_STATUSES: set[str] = {"APPROVED", "REJECTED"}


def validate_skill_transition(
    *,
    current_status: str,
    target_status: str,
) -> tuple[bool, str | None]:
    """Validate a Skill Manager lifecycle transition strictly."""
    if target_status not in ALL_SKILL_STATUSES:
        return False, f"Statut skill cible invalide : '{target_status}'."
    if current_status == target_status:
        return False, f"Le skill est déjà au statut '{current_status}'."
    allowed = ALLOWED_SKILL_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        return (
            False,
            f"Transition interdite de '{current_status}' vers '{target_status}'.",
        )
    return True, None
