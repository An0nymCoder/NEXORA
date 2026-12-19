from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.agent import Agent
from app.database.models.mission import Mission, MissionDependency
from app.database.models.plan_draft import AwaPlanDraft
from app.modules.phase5.constants import UNAVAILABLE_AGENT_STATUSES


@dataclass(slots=True)
class OrchestrationPlanNode:
    """Deterministic node produced from the Awa mission DAG."""

    mission: Mission
    wave: int
    is_parallel: bool
    dependency_ids: list[str]
    external_dependency_ids: list[str]


async def collect_mission_subtree(
    session: AsyncSession, root: Mission
) -> list[Mission]:
    """Return the root mission and all recursive subtasks, deterministically ordered."""
    collected: dict[uuid.UUID, Mission] = {root.id: root}
    frontier: list[uuid.UUID] = [root.id]
    while frontier:
        parent_ids = frontier
        frontier = []
        rows = (
            await session.execute(
                select(Mission)
                .where(
                    Mission.organization_id == root.organization_id,
                    Mission.parent_mission_id.in_(parent_ids),
                )
                .order_by(Mission.created_at.asc(), Mission.id.asc())
            )
        ).scalars().all()
        for row in rows:
            if row.id not in collected:
                collected[row.id] = row
                frontier.append(row.id)
    return sorted(collected.values(), key=lambda m: (m.created_at, str(m.id)))


async def load_dependency_edges(
    session: AsyncSession, mission_ids: list[uuid.UUID]
) -> list[MissionDependency]:
    if not mission_ids:
        return []
    rows = (
        await session.execute(
            select(MissionDependency).where(MissionDependency.mission_id.in_(mission_ids))
        )
    ).scalars().all()
    return sorted(rows, key=lambda e: (str(e.mission_id), str(e.depends_on_mission_id)))


def build_deterministic_dag(
    missions: list[Mission], edges: list[MissionDependency]
) -> list[OrchestrationPlanNode]:
    """Topologically order missions into waves. Raises ValueError on cycles.

    Determinism rules:
    - nodes sorted by (created_at, uuid string);
    - Kahn's algorithm uses a sorted ready queue;
    - wave = 1 + max(wave of internal dependencies);
    - two nodes share a wave => both flagged is_parallel.
    """
    by_id = {m.id: m for m in missions}
    included_ids = set(by_id)
    internal_deps: dict[uuid.UUID, set[uuid.UUID]] = {mid: set() for mid in included_ids}
    external_deps: dict[uuid.UUID, set[uuid.UUID]] = {mid: set() for mid in included_ids}
    dependents: dict[uuid.UUID, set[uuid.UUID]] = {mid: set() for mid in included_ids}

    for edge in edges:
        if edge.mission_id not in included_ids:
            continue
        if edge.depends_on_mission_id in included_ids:
            internal_deps[edge.mission_id].add(edge.depends_on_mission_id)
            dependents[edge.depends_on_mission_id].add(edge.mission_id)
        else:
            external_deps[edge.mission_id].add(edge.depends_on_mission_id)

    def _sort_key(mid: uuid.UUID) -> tuple[object, str]:
        m = by_id[mid]
        return (m.created_at, str(mid))

    in_degree = {mid: len(deps) for mid, deps in internal_deps.items()}
    ready = sorted([mid for mid, deg in in_degree.items() if deg == 0], key=_sort_key)
    ordered: list[uuid.UUID] = []
    waves: dict[uuid.UUID, int] = {}

    while ready:
        current = ready.pop(0)
        ordered.append(current)
        current_wave = 1
        for dep in internal_deps[current]:
            current_wave = max(current_wave, waves.get(dep, 1) + 1)
        waves[current] = current_wave
        for child in sorted(dependents[current], key=_sort_key):
            in_degree[child] -= 1
            if in_degree[child] == 0:
                ready.append(child)
                ready.sort(key=_sort_key)

    if len(ordered) != len(included_ids):
        raise ValueError("Cycle détecté dans le graphe de dépendances des missions.")

    wave_counts: dict[int, int] = {}
    for mid in ordered:
        wave_counts[waves[mid]] = wave_counts.get(waves[mid], 0) + 1

    nodes: list[OrchestrationPlanNode] = []
    for mid in ordered:
        wave = waves[mid]
        nodes.append(
            OrchestrationPlanNode(
                mission=by_id[mid],
                wave=wave,
                is_parallel=wave_counts[wave] > 1,
                dependency_ids=sorted(str(d) for d in internal_deps[mid]),
                external_dependency_ids=sorted(str(d) for d in external_deps[mid]),
            )
        )
    return nodes


def compute_orchestration_status(statuses: list[str]) -> str:
    """Deterministic aggregate preparation status for an orchestration."""
    if not statuses:
        return "BLOCKED"
    if all(s in {"COMPLETED", "CANCELLED"} for s in statuses):
        return "COMPLETED" if all(s == "COMPLETED" for s in statuses) else "CANCELLED"
    if any(
        s in {"BLOCKED", "FAILED", "AWAITING_APPROVAL", "PENDING_ASSIGNMENT"}
        for s in statuses
    ):
        return "BLOCKED"
    if all(s in {"READY", "COMPLETED"} for s in statuses):
        return "READY"
    return "ACTIVE"


async def is_mission_approved(session: AsyncSession, mission: Mission) -> bool:
    """Return True if the mission's plan was approved and is not awaiting CEO approval."""
    if mission.status in {"draft", "awaiting_approval", "cancelled", "failed"}:
        return False
    if not mission.requires_ceo_approval:
        return True
    if mission.approval_notes.strip():
        return True
    draft_rows = (
        await session.execute(
            select(AwaPlanDraft).where(
                AwaPlanDraft.organization_id == mission.organization_id,
                AwaPlanDraft.status == "APPROVED",
            )
        )
    ).scalars().all()
    return any(str(mission.id) in (draft.created_mission_ids or []) for draft in draft_rows)


async def is_valid_active_lead(agent: Agent | None, department_id: uuid.UUID) -> bool:
    if agent is None:
        return False
    if agent.phase != 1 or not agent.is_lead or not agent.is_enabled:
        return False
    if agent.is_executable:
        return False
    if agent.status.lower() in UNAVAILABLE_AGENT_STATUSES:
        return False
    if agent.department_id != department_id:
        return False
    return True


async def active_assignment_for(
    session: AsyncSession, mission_id: uuid.UUID
):
    from app.database.models.collaboration import TaskAssignment

    return (
        await session.execute(
            select(TaskAssignment).where(
                TaskAssignment.mission_id == mission_id,
                TaskAssignment.status == "ACTIVE",
            )
        )
    ).scalar_one_or_none()
