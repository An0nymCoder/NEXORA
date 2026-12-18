from __future__ import annotations

import uuid
from collections import deque

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.mission import Mission, MissionDependency


async def would_create_cycle(
    session: AsyncSession,
    *,
    mission_id: uuid.UUID,
    depends_on_mission_id: uuid.UUID,
) -> bool:
    """Return True if adding edge (mission_id -> depends_on_mission_id) creates a cycle."""
    if mission_id == depends_on_mission_id:
        return True

    # Traverse dependencies starting from depends_on_mission_id.
    # If mission_id is reachable, adding mission_id -> depends_on_mission_id forms a cycle.
    visited: set[uuid.UUID] = set()
    queue: deque[uuid.UUID] = deque([depends_on_mission_id])

    while queue:
        current = queue.popleft()
        if current == mission_id:
            return True
        if current in visited:
            continue
        visited.add(current)

        rows = await session.execute(
            select(MissionDependency.depends_on_mission_id).where(
                MissionDependency.mission_id == current
            )
        )
        for (next_id,) in rows.fetchall():
            if next_id not in visited:
                queue.append(next_id)

    return False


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
