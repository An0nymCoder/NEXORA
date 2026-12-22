from __future__ import annotations

from typing import Literal

# Phase 5 preparation states. IN_PROGRESS / COMPLETED / FAILED are execution states that
# Phase 5 may observe (legacy persisted missions) but must never trigger by itself.
PHASE5_TASK_STATUSES: tuple[str, ...] = (
    "PENDING_ASSIGNMENT",
    "ASSIGNED",
    "BLOCKED",
    "READY",
    "AWAITING_APPROVAL",
    "CANCELLED",
    "FAILED",
    "IN_PROGRESS",
    "COMPLETED",
)

PREPARATION_TASK_STATUSES: tuple[str, ...] = (
    "PENDING_ASSIGNMENT",
    "ASSIGNED",
    "BLOCKED",
    "READY",
    "AWAITING_APPROVAL",
    "CANCELLED",
)

EXECUTION_TASK_STATUSES: tuple[str, ...] = ("IN_PROGRESS", "COMPLETED", "FAILED")

# Explicit preparation state machine. Execution states are intentionally unreachable.
ALLOWED_PREPARATION_TRANSITIONS: dict[str, set[str]] = {
    "PENDING_ASSIGNMENT": {"ASSIGNED", "BLOCKED", "AWAITING_APPROVAL", "CANCELLED"},
    "ASSIGNED": {"READY", "BLOCKED", "AWAITING_APPROVAL", "CANCELLED"},
    "BLOCKED": {"PENDING_ASSIGNMENT", "ASSIGNED", "READY", "AWAITING_APPROVAL", "CANCELLED"},
    "AWAITING_APPROVAL": {"ASSIGNED", "BLOCKED", "READY", "CANCELLED"},
    "READY": {"ASSIGNED", "BLOCKED", "AWAITING_APPROVAL", "CANCELLED"},
    "CANCELLED": set(),
    # Execution states are terminal for Phase 5.
    "IN_PROGRESS": set(),
    "COMPLETED": set(),
    "FAILED": set(),
}

MESSAGE_TYPES: tuple[str, ...] = (
    "INFORMATION_REQUEST",
    "INFORMATION_RESPONSE",
    "COLLABORATION_REQUEST",
    "COLLABORATION_RESPONSE",
    "TASK_NOTIFICATION",
    "DEPENDENCY_NOTIFICATION",
    "DELIVERABLE_HANDOFF",
    "BLOCKER_REPORT",
    "PROGRESS_REPORT",
    "APPROVAL_REQUEST",
    "APPROVAL_RESPONSE",
    "SYSTEM_NOTIFICATION",
)

MessageType = Literal[
    "INFORMATION_REQUEST",
    "INFORMATION_RESPONSE",
    "COLLABORATION_REQUEST",
    "COLLABORATION_RESPONSE",
    "TASK_NOTIFICATION",
    "DEPENDENCY_NOTIFICATION",
    "DELIVERABLE_HANDOFF",
    "BLOCKER_REPORT",
    "PROGRESS_REPORT",
    "APPROVAL_REQUEST",
    "APPROVAL_RESPONSE",
    "SYSTEM_NOTIFICATION",
]

MESSAGE_STATUSES: tuple[str, ...] = ("SENT", "READ", "ARCHIVED")

COLLABORATION_STATUSES: tuple[str, ...] = (
    "PENDING",
    "ACCEPTED",
    "REJECTED",
    "COMPLETED",
    "CANCELLED",
)

COLLABORATION_APPROVAL_STATUSES: tuple[str, ...] = (
    "NOT_REQUIRED",
    "PENDING",
    "APPROVED",
    "REJECTED",
)

GOVERNANCE_REQUEST_TYPES: tuple[str, ...] = (
    "COLLABORATION_APPROVAL",
    "REASSIGNMENT",
    "MISSION_BLOCK",
    "MISSION_UNBLOCK",
    "MISSION_CANCEL",
)

GOVERNANCE_STATUSES: tuple[str, ...] = ("PENDING", "APPROVED", "REJECTED", "CANCELLED")

ORCHESTRATION_STATUSES: tuple[str, ...] = (
    "ACTIVE",
    "BLOCKED",
    "READY",
    "CANCELLED",
    "COMPLETED",
)

WORKFLOW_STATUSES: tuple[str, ...] = (
    "CREATED",
    "ACTIVE",
    "BLOCKED",
    "READY",
    "CANCELLED",
    "COMPLETED",
)

ASSIGNMENT_STATUSES: tuple[str, ...] = ("ACTIVE", "REASSIGNED", "CANCELLED")

ORCHESTRATION_STRATEGIES: tuple[str, ...] = ("dependency_wave",)

# Keys that would let a message carry out governance or execution side effects. Structured
# message payloads are informational only: they must never grant permissions or launch work.
FORBIDDEN_MESSAGE_PAYLOAD_KEYS: frozenset[str] = frozenset(
    {
        "permissions",
        "permission",
        "grant_permission",
        "role",
        "roles",
        "is_superuser",
        "activate_agent",
        "activate_specialist",
        "enable_agent",
        "execute",
        "execution",
        "execute_mission",
        "run",
        "run_agent",
        "launch",
        "antigravity",
        "antigravity_runtime_enabled",
        "skill_execution",
        "execute_skill",
        "ceo_approval",
        "approve",
        "system_prompt_override",
        "api_key",
        "apikey",
        "password",
        "password_hash",
        "ceo_initial_password",
        "secret",
        "jwt_secret_key",
        "private_key",
        "access_token",
        "refresh_token",
        "token",
        "authorization",
    }
)

# Declared availability values that prevent a delegation. Agent.status is the declared
# availability field already persisted by Phase 1/2 bootstrap.
UNAVAILABLE_AGENT_STATUSES: frozenset[str] = frozenset(
    {"offline", "disabled", "suspended", "unavailable", "maintenance"}
)
