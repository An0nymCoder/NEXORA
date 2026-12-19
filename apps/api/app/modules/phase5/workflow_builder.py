from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.collaboration import (
    Orchestration,
    OrchestrationTask,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowStep,
)
from app.modules.phase5.orchestrator import OrchestrationPlanNode


async def build_workflow_for_orchestration(
    session: AsyncSession,
    *,
    orchestration: Orchestration,
    nodes: list[OrchestrationPlanNode],
    tasks_by_mission: dict[uuid.UUID, OrchestrationTask],
    name: str,
) -> tuple[WorkflowDefinition, WorkflowInstance, list[WorkflowStep]]:
    """Create the persisted DAG workflow definition/instance/steps for an orchestration."""
    ordered_nodes = sorted(nodes, key=lambda n: (n.wave, n.mission.created_at, str(n.mission.id)))
    definition_payload: dict[str, Any] = {
        "strategy": "dag",
        "waves": sorted({n.wave for n in ordered_nodes}),
        "steps": [
            {
                "mission_id": str(n.mission.id),
                "title": n.mission.title,
                "wave": n.wave,
                "is_parallel": n.is_parallel,
                "depends_on": n.dependency_ids,
                "external_depends_on": n.external_dependency_ids,
            }
            for n in ordered_nodes
        ],
    }
    definition = WorkflowDefinition(
        organization_id=orchestration.organization_id,
        mission_id=orchestration.mission_id,
        orchestration_id=orchestration.id,
        name=name,
        strategy="dag",
        version=1,
        is_active=True,
        definition_payload=definition_payload,
    )
    session.add(definition)
    await session.flush()

    instance = WorkflowInstance(
        organization_id=orchestration.organization_id,
        definition_id=definition.id,
        mission_id=orchestration.mission_id,
        orchestration_id=orchestration.id,
        status="CREATED",
        current_wave=1 if ordered_nodes else 0,
    )
    session.add(instance)
    await session.flush()

    steps: list[WorkflowStep] = []
    for sequence, node in enumerate(ordered_nodes, start=1):
        task = tasks_by_mission.get(node.mission.id)
        step = WorkflowStep(
            workflow_instance_id=instance.id,
            mission_id=node.mission.id,
            orchestration_task_id=task.id if task else None,
            step_key=str(node.mission.id),
            sequence=sequence,
            wave=node.wave,
            is_parallel=node.is_parallel,
            status=task.status if task else "PENDING_ASSIGNMENT",
            depends_on_step_ids=list(node.dependency_ids),
        )
        session.add(step)
        steps.append(step)
    await session.flush()
    return definition, instance, steps
