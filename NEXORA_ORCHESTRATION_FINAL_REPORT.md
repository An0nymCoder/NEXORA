# NEXORA — Rapport Final Orchestration

- `OrchestrationService` + `build_deterministic_dag()` + `DelegationService` : transformation des plans approuvés en missions, DAG acyclique, exécution par vagues, annulation, réaffectation et blocage des spécialistes désactivés.
- Validé par `test_phase5_orchestration_delegation.py`, `test_z_phase5_7_scenarios_1_5.py`, `test_z_phase5_7_scenarios_6_9.py` et `test_final_budget_and_e2e.py` (mode simulé).
