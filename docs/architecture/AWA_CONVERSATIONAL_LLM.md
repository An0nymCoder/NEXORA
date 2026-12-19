# Architecture Conversationnelle & Connexion LLM d'Awa — Phase 4.4

## 1. Architecture globale et séparation des rôles

La **Phase 4.4** connecte l'intelligence conversationnelle d'Awa à un **AI Gateway** multi-fournisseurs (`apps/api/app/modules/ai_gateway/`) adossé à `AgentRuntimePort` / `AntigravityRuntimeAdapter` (modèle configurable), sans jamais autoriser l'exécution automatique des missions.

```text
CEO (/awa/plans — mode conversationnel)
  -> BFF Next.js (/api/awa/conversations/*)
  -> FastAPI (/api/v1/awa/conversations/*)
  -> AwaPlanningService
       ├─ Vérifie RBAC + propriété isolée par conversation_id
       ├─ Charge historique + état mémorisé (objectives, constraints, missing_info)
       ├─ Charge uniquement les skills APPROVED avec contrôle SHA-256 live
       ├─ Classifie le tour (new_request | clarification | correction | scope_change | plan_generation)
       └─ LlmGatewayAwaPlanner (PlannerPort)
            -> LlmGatewayPort (AntigravityGatewayAdapter | OllamaGatewayAdapter)
                 -> AntigravityRuntimeAdapter (--sandbox, toolPermission=strict, --model, --json-schema)
```

## 2. Configuration LLM (aucun modèle ni fournisseur codé en dur)

- **Variables principales** : `AI_DEFAULT_PROVIDER`, `AI_DEFAULT_MODEL`, `AWA_PLANNER_PROVIDER` (`antigravity`), `AWA_PLANNER_MODEL` (`gemini-4-hydrogen-low`), `AWA_PLANNER_EFFORT` (`low`), `AI_PLANNER_TIMEOUT_SECONDS` (`60`), `AI_PLANNER_RETRY_ATTEMPTS` (`2`), `AI_MAX_CONVERSATION_TURNS` (`12`), `AI_MONTHLY_BUDGET_USD` (`0` par défaut, sinon plafond mensuel vérifié sur PostgreSQL avec rejet `429`).
- **Séparation planification vs exécution** :
  - `ANTIGRAVITY_PLANNING_ENABLED` contrôle uniquement l'appel LLM conversationnel d'Awa.
  - `ANTIGRAVITY_RUNTIME_ENABLED` demeure strictement `false` pour l'exécution des missions.

## 3. Schéma JSON non récursif, approbation topologique et sécurité

- **Compatibilité Gemini (`_ConversationalLlmPlanSchema`)** : le schéma transmis via `--json-schema` sépare `_LlmSubtaskDraftSchema` (feuille à 1 niveau) et `_LlmMissionDraftSchema`, éliminant toute référence `$ref` récursive et toute union `anyOf`, tout en convertissant côté backend vers `PlannedMissionDraft`.
- **Approbation CEO (`approve_draft`)** : ordre topologique garanti (`topological_order_drafts`) afin de préserver les dépendances `depends_on_indices` quel que soit l'ordre de sortie du LLM, et projection des skills `APPROVED` distincts des sous-tâches.
- **Nettoyage des ressources** : `AntigravityGatewayAdapter` supprime le workspace éphémère de planification dans un bloc `finally`, et `AntigravityRuntimeAdapter` borne la rétention en mémoire des sessions terminées (`_prune_terminal_sessions`).
- **Récupération contrôlée** : `extract_json_object` extrait le JSON (brut ou bloc Markdown) ; en cas d'erreur de syntaxe ou de validation Pydantic/DAG, une boucle bornée (`retry_attempts`) demande la réparation au LLM. En cas d'échec final, l'API renvoie `502` / `503` / `504` sans jamais inventer une fausse réponse de succès et sans perdre le message du CEO.
- **Validation backend impérative** :
  - Seuls les 5 responsables Phase 1 (`awa`, `moussa`, `fatou`, `aminata`, `cheikh`) sont acceptés.
  - Les dépendances cycliques sont rejetées (missions et sous-tâches).
  - Tout skill non `APPROVED` ou dont l'empreinte SHA-256 de quarantaine a divergé est immédiatement exclu (et rétrogradé en `QUARANTINED`).
  - L'environnement enfant du sous-processus purge `JWT_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, clés API et mots de passe (`build_sanitized_subprocess_env`). Le LLM n'accède jamais directement à PostgreSQL ni aux secrets.
