# NEXORA — Rapport Final du Premier Test Réel Gemini d'Awa (Staging)

**Date :** 2026-12-22  
**Environnement :** `nexora_staging` (`127.0.0.1:8101` / `127.0.0.1:5443`)  
**Sauvegarde préalable :** `/tmp/pre_gemini_test.dump` (`394K`, 449 entrées TOC vérifiées)

---

## 1. Synthèse d'exécution réelle

- **Nombre réel d'appels Gemini effectués :** **3 appels** (`TC-01`, `TC-02`, `TC-03`), `0` retry (`AI_PLANNER_RETRY_ATTEMPTS=0`).
- **Modèle réellement utilisé :** `antigravity` / `gemini-4-hydrogen-low` (`effort=low`).
- **Scénarios bloqués / non exécutés :**
  - **TC-04 :** bloqué avant appel par `AiBudgetService` (`HTTP 429` — plafond `50 000` tokens atteint à `52 590` tokens cumulés).
  - **TC-05 :** non exécuté suite à l'arrêt réglementaire sur `TC-04`.

## 2. Résultats par scénario

| Scénario | Résultat | HTTP | Latence | Tokens réels | Statut draft |
|---|---|---|---|---|---|
| **TC-01** (Simple) | **Réussi** | `201` | `16 583.8 ms` | `19 834` | `PENDING_CEO_APPROVAL` |
| **TC-02** (Ambiguë) | **Réussi** | `201` | `8 001.4 ms` | `12 358` | `NEEDS_CLARIFICATION` |
| **TC-03** (Complexe) | **Réussi** | `201` | `21 427.0 ms` | `20 398` | `PENDING_CEO_APPROVAL` |
| **TC-04** (Contradictoire) | **Bloqué budget** | `429` | `30.3 ms` | `0` | — |
| **TC-05** (DAG dépendant) | **Non exécuté** | — | — | `0` | — |

## 3. Consommation de tokens & Coûts

- **Total consommé :** `52 590` tokens (`45 928` input + `6 662` output) sur 3 appels.
- **Réservations :** 3 réservations de `4 096` tokens passées à `COMMITTED`, `reserved_tokens = 0`.
- **Coûts :** `cost_status = "unavailable"` (`estimated_cost_usd = None`, aucun tarif inventé).

## 4. Qualité, JSON, DAG & Approbations CEO

- Les 3 réponses réelles Gemini ont produit un JSON structuré valide du premier coup (`retry_attempts=0`).
- `TC-01` et `TC-03` ont généré des DAG acycliques pertinents (`deps=[0]` et `deps=[0, 1]`).
- `TC-02` a identifié l'ambiguïté et posé 4 questions de clarification pertinentes sans créer de mission.
- `auto_execution_enabled=False` vérifié sur tous les brouillons persistés en base ; aucun agent ni aucune mission n'a été exécuté automatiquement.

## 5. Anomalies & Observations

1. **Consommation moyenne par appel (~17 530 tokens)** supérieure à la réservation par défaut (`4 096` tokens) et ayant atteint le plafond de `50 000` tokens après 3 appels, empêchant l'exécution de `TC-04` et `TC-05`.
2. **Protection budgétaire validée en conditions réelles** : le dépassement après `TC-03` a immédiatement déclenché le blocage `HTTP 429` sur `TC-04` (en `30.3 ms`, sans appel Gemini).

## 6. État final de tous les verrous & bases

- `planning_llm_enabled`: **`False`** (désactivé immédiatement après les tests et API staging redémarrée).
- `mission_runtime_enabled`: **`False`** / `runtime_enabled`: **`False`**.
- `SKILLS_ALLOW_SCRIPT_EXECUTION`: **`False`** / `auto_execution_enabled`: **`False`**.
- 5 responsables : `is_enabled=True`, **`is_executable=False`**.
- 18 spécialistes : **`is_enabled=False`**, **`is_executable=False`**.
- `nexora_staging` : données de test préservées (`conversations`, `awa_plan_drafts`, `ai_budget_accounts`).
- `nexora_dev` : **intacte** en `20261219_0009`.

## 7. Livrables produits

- [AWA_GEMINI_TC01_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TC01_REPORT.md)
- [AWA_GEMINI_TC02_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TC02_REPORT.md)
- [AWA_GEMINI_TC03_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TC03_REPORT.md)
- [AWA_GEMINI_TC04_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TC04_REPORT.md)
- [AWA_GEMINI_TC05_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TC05_REPORT.md)
- [AWA_GEMINI_QUALITY_EVALUATION.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_QUALITY_EVALUATION.md)
- [AWA_GEMINI_TOKEN_USAGE_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TOKEN_USAGE_REPORT.md)
- [AWA_GEMINI_FIRST_REAL_TEST_FINAL_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_FIRST_REAL_TEST_FINAL_REPORT.md)

---

### Verdict final

**AWA VALIDÉE AVEC RÉSERVES**

*(Awa a démontré sa capacité réelle de compréhension, clarification, décomposition multi-départements, construction de DAG et respect des verrous CEO avec `gemini-4-hydrogen-low`, et le garde-fou `AI_MONTHLY_TOKEN_LIMIT=50000` a effectivement bloqué `TC-04` (`HTTP 429`). Les réserves portent sur la non-exécution de `TC-04` et `TC-05` suite au plafond de 50 000 tokens atteint après 3 appels (~17 530 tokens/appel), ainsi que sur l'absence de tarification USD officielle configurée. Le planning Gemini est désormais désactivé (`planning_llm_enabled: false`).)*
