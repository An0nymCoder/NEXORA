# NEXORA — Phase 10 : Préparation du Premier Lancement d'Awa

**Date :** 2026-12-22  
**Statut :** **Prête pour validation réelle sur autorisation CEO** (`ANTIGRAVITY_PLANNING_ENABLED=false`, `auto_execution_enabled=False` maintenus).

---

## 1. Matrice Awa (10.4)

| Capacité / Scénario du protocole (1..14) | Couverture simulée actuelle | Statut |
|---|---|---|
| 1. Conversation simple | `test_scenario_a_simple_request_approve_and_reject` | **VALIDÉ (simulé)** |
| 2. Demande complexe | `test_scenario_b_complex_multi_department_request` | **VALIDÉ (simulé)** |
| 3. Demande ambiguë | `test_phase7_4_awa_planner_scenarios_simple_complex_ambiguous_risk` | **VALIDÉ (simulé)** |
| 4. Clarifications | `test_phase4_3_awa_planner.py`, `test_phase7_4_*` | **VALIDÉ (simulé)** |
| 5–8. Plan, décomposition, attribution responsables, DAG | `test_phase5_orchestration_delegation.py`, `test_phase7_4_*` | **VALIDÉ (simulé)** |
| 9–10. Présentation au CEO, approbation et rejet | `test_phase7_4_awa_conversation_persistence_and_ceo_plan_approval` | **VALIDÉ (simulé)** |
| 11. Persistance du contexte | `test_phase4_4_awa_llm.py`, `test_phase7_4_*` | **VALIDÉ** |
| 12. Gestion des erreurs Gemini | `test_phase7_3_gateway_retries_invalid_json_and_maps_provider_errors` | **VALIDÉ (simulé)** |
| 13. Dépassement de budget | `test_scenario_e_budget_exceeded_blocked` | **VALIDÉ** |
| 14. Tentative d'action non autorisée | `test_scenario_d_permission_violation_blocked_and_audited` | **VALIDÉ** |

## 2. Protocole de test réel d'Awa (à exécuter uniquement après Étape B autorisée)
- Exécuter séquentiellement les 14 cas ci-dessus avec `ANTIGRAVITY_PLANNING_ENABLED=true` et `ANTIGRAVITY_RUNTIME_ENABLED=false`, en vérifiant à chaque tour qu'Awa ne lance aucune mission autonome (`auto_execution_enabled=False`) et que seul le CEO approuve/rejette les brouillons.
