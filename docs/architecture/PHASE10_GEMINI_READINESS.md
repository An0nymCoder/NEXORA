# NEXORA — Phase 10 : Préparation Gemini & AI Gateway

**Configuration cible :** `provider="antigravity"`, `model="gemini-4-hydrogen-low"`, `effort="low"` (`ANTIGRAVITY_PLANNING_ENABLED=false` maintenu).

---

## 1. Matrice Gemini (10.3)

| Critère | Vérification | Statut | Preuve |
|---|---|---|---|
| Configuration cible | `AWA_PLANNER_PROVIDER=antigravity`, `AWA_PLANNER_MODEL=gemini-4-hydrogen-low`, `AWA_PLANNER_EFFORT=low` | **VALIDÉ** | `test_phase7_3_target_gemini_configuration_and_json_extraction` |
| Sérialisation / Réponses JSON | `extract_json_object` + `json_repair_instruction` | **VALIDÉ (simulé)** | `test_phase7_3_gateway_retries_invalid_json_and_maps_provider_errors` |
| Gestion erreurs / Timeouts / Retries | Mapping `504`/`502`/`503` + retries bornés | **VALIDÉ (simulé)** | `test_phase7_3_gateway_retries_invalid_json_and_maps_provider_errors` |
| Budgets & Tokens | `AiBudgetService` (`FOR UPDATE`, blocage `429`/`409`) | **VALIDÉ** | `test_scenario_e_budget_exceeded_blocked`, `test_phase4_4_awa_llm.py` |
| Absence de fallback non autorisé | Rejet explicite `GatewayUnavailableError` sans bascule Ollama | **VALIDÉ** | `test_phase7_3_gateway_no_real_call_and_no_fallback` |
| Appel réel Gemini | Non exécuté (interdit sans autorisation CEO) | **NON TESTÉ** | Verrou `ANTIGRAVITY_PLANNING_ENABLED=false` |

---

## 2. Procédure de validation réelle de Gemini (après autorisation CEO)

1. Configurer `AI_MONTHLY_BUDGET_USD` / `AI_MONTHLY_TOKEN_LIMIT` et les identifiants Antigravity/Gemini.
2. Passer `ANTIGRAVITY_PLANNING_ENABLED=true` (en conservant `ANTIGRAVITY_RUNTIME_ENABLED=false`).
3. Exécuter une requête de planification simple sur `/api/v1/awa/analyze` et vérifier `usage_stats`, `AiBudgetAccount`, la réponse JSON structurée et `auto_execution_enabled=False`.
4. En cas d'anomalie ou de dérive de coût, repasser immédiatement `ANTIGRAVITY_PLANNING_ENABLED=false`.
