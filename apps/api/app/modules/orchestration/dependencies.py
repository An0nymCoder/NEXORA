from __future__ import annotations

import uuid
from collections import defaultdict, deque

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.mission import Mission, MissionDependency


async def _load_dependency_graph(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID | None = None,
) -> dict[uuid.UUID, list[uuid.UUID]]:
    """Load MissionDependency DAG edges in a single query."""
    adj: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)

    dep_stmt = select(MissionDependency.mission_id, MissionDependency.depends_on_mission_id)
    if organization_id is not None:
        dep_stmt = dep_stmt.join(Mission, Mission.id == MissionDependency.mission_id).where(
            Mission.organization_id == organization_id
        )
    for m_id, dep_id in (await session.execute(dep_stmt)).fetchall():
        adj[m_id].append(dep_id)

    return adj


async def would_create_cycle(
    session: AsyncSession,
    *,
    mission_id: uuid.UUID,
    depends_on_mission_id: uuid.UUID,
    organization_id: uuid.UUID | None = None,
) -> bool:
    """Return True if adding edge (mission_id -> depends_on_mission_id) creates a cycle."""
    if mission_id == depends_on_mission_id:
        return True

    adj = await _load_dependency_graph(session, organization_id=organization_id)
    visited: set[uuid.UUID] = set()
    queue: deque[uuid.UUID] = deque([depends_on_mission_id])

    while queue:
        current = queue.popleft()
        if current == mission_id:
            return True
        if current in visited:
            continue
        visited.add(current)

        for next_id in adj.get(current, ()):
            if next_id not in visited:
                queue.append(next_id)

    return False


async def validate_parent_hierarchy(
    session: AsyncSession,
    *,
    parent_mission_id: uuid.UUID,
    organization_id: uuid.UUID,
    child_mission_id: uuid.UUID | None = None,
    max_depth: int = 5,
) -> tuple[bool, str | None]:
    """Validate parent_mission_id has no cycle and does not exceed max nesting depth."""
    parent_rows = (
        await session.execute(
            select(Mission.id, Mission.parent_mission_id).where(
                Mission.organization_id == organization_id
            )
        )
    ).fetchall()
    parent_map = {row[0]: row[1] for row in parent_rows}

    depth = 1
    current: uuid.UUID | None = parent_mission_id
    seen: set[uuid.UUID] = set()
    while current is not None:
        if child_mission_id is not None and current == child_mission_id:
            return False, "Hiérarchie parente circulaire détectée."
        if current in seen:
            return False, "Hiérarchie parente circulaire existante détectée."
        seen.add(current)
        if depth > max_depth:
            return False, f"Profondeur maximale de sous-tâches dépassée ({max_depth})."
        current = parent_map.get(current)
        depth += 1
    return True, None


async def get_unmet_dependencies(
    session: AsyncSession,
    *,
    mission_id: uuid.UUID,
) -> list[Mission]:
    """Return prerequisite missions that are not yet completed."""
    stmt = (
        select(Mission)
        .join(MissionDependency, MissionDependency.depends_on_mission_id == Mission.id)
        .where(MissionDependency.mission_id == mission_id)
        .where(Mission.status != "completed")
    )
    return list((await session.execute(stmt)).scalars().all())
