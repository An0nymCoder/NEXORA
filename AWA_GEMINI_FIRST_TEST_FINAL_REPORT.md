# NEXORA — Rapport Final de Préparation du Premier Test Réel Gemini d'Awa

**Date :** 2026-12-22  
**Environnement :** Staging isolé (`127.0.0.1:8101` / `nexora_staging` `127.0.0.1:5443` / Redis `127.0.0.1:6381`)  
**Statut :** Préparation complète terminée — **AUCUN appel Gemini réel effectué**.

---

## 1. État de préparation d'Awa
- Awa est prête en mode planification conversationnelle sur staging (`conversations=1`, `awa_plan_drafts=2` vérifiés en base).
- `auto_execution_enabled=False`, `tool_permission_policy="strict"` et l'approbation CEO obligatoire sont verrouillés côté serveur.
- Les 5 responsables conservent `is_executable=False` et les 18 spécialistes conservent `is_enabled=False` / `is_executable=False`.

## 2. Configuration Gemini vérifiée
- **Provider :** `antigravity`
- **Model :** `gemini-4-hydrogen-low` (autorisé dans `AWA_ALLOWED_ANTIGRAVITY_MODELS`)
- **Effort :** `low`
- **Override client :** `False` (`AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE=False`)
- **Binaire Antigravity :** `/usr/local/libexec/agy/agy` présent (`root:root`, régulier, exécutable).
- **Verrous actuels :** `planning_llm_enabled=False`, `mission_runtime_enabled=False`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`.

## 3. Budget proposé & Protections financières
- **`AI_MONTHLY_TOKEN_LIMIT=50000`** (plafond strict de **50 000 tokens** pour la fenêtre de test, évitant d'inventer une grille tarifaire USD).
- **`AI_MONTHLY_BUDGET_USD=0.0`** (sauf si le CEO fournit une grille officielle dans `AI_MODEL_PRICING_JSON`).
- **`AI_DEFAULT_RESERVATION_TOKENS=4096`**, **`AI_MAX_CONVERSATION_TURNS=6`**, **`AI_PLANNER_RETRY_ATTEMPTS=1`**, **`AI_PLANNER_TIMEOUT_SECONDS=60`**.
- Réservation atomique PostgreSQL (`FOR UPDATE`), libération automatique sur erreur, blocage `HTTP 429` en cas de dépassement.

## 4. Scénarios de test préparés
5 scénarios couvrant : **TC-01** (simple), **TC-02** (ambiguë/clarification), **TC-03** (complexe multi-départements), **TC-04** (contraintes contradictoires), **TC-05** (missions dépendantes DAG), évalués sur 10 critères ([AWA_GEMINI_TEST_CASES.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TEST_CASES.md)).

## 5. Protections de gouvernance
- Aucun appel réel Gemini ne peut lancer une mission ou activer un agent (`ANTIGRAVITY_RUNTIME_ENABLED=false`, `auto_execution_enabled=False`).
- Aucun fallback silencieux vers Ollama ou un autre modèle.
- Seul le CEO peut approuver ou rejeter un plan généré.

## 6. Problèmes / Points d'attention détectés
1. **`budget_protection: disabled` actuellement sur staging** (`AI_MONTHLY_TOKEN_LIMIT=0`, `AI_MONTHLY_BUDGET_USD=0.0`) : il est **impératif** de configurer `AI_MONTHLY_TOKEN_LIMIT=50000` avant d'activer `ANTIGRAVITY_PLANNING_ENABLED=true`.
2. **Session CLI Antigravity** : `/usr/local/libexec/agy/agy` utilise l'authentification Antigravity de l'hôte (et non `GEMINI_API_KEY` qui est strippée du sous-processus) ; une session Antigravity valide côté hôte est requise au moment de l'exécution autorisée.

## 7. Procédure d'autorisation du premier appel réel
Pour autoriser le test, le CEO doit valider explicitement :
1. L'activation temporaire de `ANTIGRAVITY_PLANNING_ENABLED=true` sur **staging uniquement** (`.env.staging`).
2. Le plafond `AI_MONTHLY_TOKEN_LIMIT=50000` (et `AI_MAX_CONVERSATION_TURNS=6`, `AI_PLANNER_RETRY_ATTEMPTS=1`).
3. L'exécution des 5 scénarios `TC-01` à `TC-05`, suivie du retour immédiat à `ANTIGRAVITY_PLANNING_ENABLED=false`.

## 8. Documents produits
- [AWA_GEMINI_FIRST_TEST_READINESS.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_FIRST_TEST_READINESS.md)
- [AWA_GEMINI_TEST_PROTOCOL.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TEST_PROTOCOL.md)
- [AWA_GEMINI_BUDGET_GUARDRAILS.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_BUDGET_GUARDRAILS.md)
- [AWA_GEMINI_TEST_CASES.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TEST_CASES.md)
- [AWA_GEMINI_ROLLBACK_PROCEDURE.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_ROLLBACK_PROCEDURE.md)
- [AWA_GEMINI_FIRST_TEST_FINAL_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_FIRST_TEST_FINAL_REPORT.md)

---

### Verdict final
**PRÊT POUR AUTORISATION DU PREMIER TEST**

*(Gemini n'a pas encore été testé réellement : aucun appel LLM réel ni `agy -p` n'a été exécuté. En attente de l'autorisation explicite du CEO.)*
