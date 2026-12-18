# `core/orchestration`

Orchestration des workflows, machine à états des missions, validation DAG des dépendances et contrat `PlannerPort` d'Awa (Phase 3).

- Implémentation active intégrée dans `apps/api/app/modules/orchestration/` (`state_machine.py`, `dependencies.py`, `delegation_policy.py`, `planner.py`).
- Statuts officiels (`DocTechnique/04_AGENT_ENGINE_ET_WORKFLOWS.md`) : `draft`, `planned`, `awaiting_approval`, `queued`, `running`, `blocked`, `review`, `completed`, `failed`, `cancelled`.
- `PlannerPort` isole Awa de la future Phase 4 (`AI Gateway`) ; la Phase 3 utilise `ControlledCoordinatorPlanner` (`controlled_simulation`).
