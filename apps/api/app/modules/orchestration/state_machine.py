from __future__ import annotations

from typing import Literal

MissionStatus = Literal[
    "draft",
    "planned",
    "awaiting_approval",
    "queued",
    "running",
    "blocked",
    "review",
    "completed",
    "failed",
    "cancelled",
]

MissionPriority = Literal["low", "normal", "high", "urgent"]

ALL_MISSION_STATUSES: tuple[str, ...] = (
    "draft",
    "planned",
    "awaiting_approval",
    "queued",
    "running",
    "blocked",
    "review",
    "completed",
    "failed",
    "cancelled",
)

# Aligné strictement sur DocTechnique/04_AGENT_ENGINE_ET_WORKFLOWS.md (§4)
ALLOWED_MISSION_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"planned", "awaiting_approval", "cancelled"},
    "planned": {"awaiting_approval", "queued", "cancelled"},
    "awaiting_approval": {"queued", "blocked", "cancelled"},
    "queued": {"running", "blocked", "cancelled"},
    "running": {"review", "blocked", "failed", "cancelled"},
    "blocked": {"queued", "running", "cancelled"},
    "review": {"completed", "running", "failed", "cancelled"},
    "failed": {"queued", "awaiting_approval", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}

REOPEN_ALLOWED_TARGETS: set[str] = {"review", "queued"}


def validate_mission_transition(
    *,
    current_status: str,
    target_status: str,
    reopen: bool = False,
    requires_ceo_approval: bool = False,
) -> tuple[bool, str | None]:
    """Validate a mission status transition against the state machine."""
    if target_status not in ALL_MISSION_STATUSES:
        return False, f"Statut cible invalide : '{target_status}'."

    if current_status == target_status:
        return False, f"La mission est déjà au statut '{current_status}'."

    if current_status == "failed" and target_status == "queued" and requires_ceo_approval:
        return (
            False,
            "Cette mission requiert une approbation CEO : relancez via 'awaiting_approval'.",
        )

    if current_status == "completed":
        if reopen and target_status in REOPEN_ALLOWED_TARGETS:
            return True, None
        return (
            False,
            "Une mission terminée ne peut être rouverte que par une action explicite 'reopen'.",
        )

    allowed = ALLOWED_MISSION_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        return (
            False,
            f"Transition interdite : '{current_status}' -> '{target_status}'.",
        )

    return True, None
