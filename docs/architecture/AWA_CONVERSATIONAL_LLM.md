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

- **Variables principales** : `AI_DEFAULT_PROVIDER`, `AI_DEFAULT_MODEL`, `AWA_PLANNER_PROVIDER` (`antigravity`), `AWA_PLANNER_MODEL` (`gemini-4-hydrogen-low`), `AWA_PLANNER_EFFORT` (`low`), `AI_PLANNER_TIMEOUT_SECONDS` (`60`), `AI_PLANNER_RETRY_ATTEMPTS` (`2`), `AI_MAX_CONVERSATION_TURNS` (`12`), `AI_MONTHLY_BUDGET_USD` et `AI_MONTHLY_TOKEN_LIMIT` (`0` = désactivé ; voir §5).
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

## 4. Phase 4.5 — Dépendances hiérarchiques (AUD-01)

Trois espaces de références distincts, jamais mélangés :

| Champ | Porté par | Référence |
|---|---|---|
| `depends_on_indices` | mission principale | `ref_index` d'autres missions principales |
| `depends_on_indices` | sous-tâche | `ref_index` des sous-tâches **sœurs** (même parent) |
| `depends_on_mission_indices` | sous-tâche uniquement | `ref_index` d'une mission principale **externe** |

`_validate_plan_dag` construit un graphe global (nœuds `M:i` et `S:i:j`, arête de confinement mission → ses sous-tâches) et rejette : références inexistantes, auto-dépendances, dépendance d'une sous-tâche vers sa propre mission parente, `depends_on_mission_indices` sur une mission principale, et tout cycle (y compris les cycles « logiques » passant par la hiérarchie : M0 → M1 ∋ S1.0 → M0). La validation s'exécute à la sortie du LLM (erreur `GatewayInvalidOutputError` → boucle de réparation) **et** avant toute création lors de `approve_draft` (HTTP 409, aucune mission créée). L'approbation crée d'abord les missions en ordre topologique (identifiants PostgreSQL connus), puis les sous-tâches dont les `depends_on_mission_ids` combinent frères et missions externes ; toutes les arêtes sont persistées dans `mission_dependencies`.

## 5. Contrôle d'accès, budget, coûts et routage (Phase 4.5)

- **Conversations (AUD-02)** : `POST /awa/analyze` avec `conversation_id` exige existence, organisation et `owner_user_id == acteur`. Tout échec renvoie un `404 « Conversation introuvable. »` identique (aucun oracle d'existence).
- **Réservation atomique (AUD-03)** : tables `ai_budget_accounts` (une ligne par organisation et mois UTC `YYYY-MM`) et `ai_budget_reservations` (historique auditable). `AiBudgetService.reserve` verrouille la ligne de compte (`INSERT … ON CONFLICT DO NOTHING` puis `SELECT … FOR UPDATE`), libère les réservations expirées (`AI_RESERVATION_TTL_SECONDS`), vérifie `dépensé + réservé + enveloppe` contre le budget USD et la limite de tokens, puis réserve **avant** l'appel fournisseur. `commit_reservation` réconcilie sur les tokens réels ; `release_reservation` libère sur erreur/timeout/annulation ; une réservation expirée reste réglable une seule fois. PostgreSQL est la seule source de vérité (Redis n'intervient pas). Le changement de mois crée un compte neuf. Chemins protégés : `create_awa_conversation`/`send_awa_conversation_message` et `analyze_and_create_draft(use_runtime=True)` ; il n'existe aucun autre appel fournisseur.
- **Coûts (AUD-04)** : `AI_MODEL_PRICING_JSON` (`"provider:model"` ou `"model"` → `input_per_1m_usd`/`output_per_1m_usd`). Statuts : `known` (coût fourni par le fournisseur), `estimated` (tokens réels × tarif configuré), `local_free` (Ollama local, tokens comptés), `unavailable` (coût `null`, jamais `0`). Si `AI_MONTHLY_BUDGET_USD > 0` et qu'aucune valorisation n'existe pour le modèle, l'appel est refusé (`409`). `AI_MONTHLY_TOKEN_LIMIT` plafonne les tokens par organisation même sans prix, vérifié sous le même verrou ; le statut Awa expose limite, usage, réservations, `cost_status` et `budget_protection`.
- **Routage (AUD-05)** : provider, modèle et effort viennent de `AWA_PLANNER_*`. Un override client est refusé (`403`) sauf si `AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE=true` ; il est alors validé (fournisseur supporté, modèle dans `AWA_ALLOWED_*_MODELS`, effort dans l'énumération du schéma, Ollama uniquement si `OLLAMA_PLANNING_ENABLED=true`). `provider="ollama"` ne contourne donc jamais `ANTIGRAVITY_PLANNING_ENABLED=false`, et l'adaptateur Antigravity refuse tout appel réel tant que ce paramètre est `false`.
- **Pipeline unique (AUD-06)** : l'ancien `AntigravityAwaPlanner` (schéma récursif, workspace propre) est supprimé ; le seul chemin est `LlmGatewayAwaPlanner → LlmGatewayPort → Antigravity/Ollama adapter`.

### Limites restantes

- Le prix réel facturé par Antigravity n'est pas exposé : sans tarif configuré le coût est « indisponible » et seule la limite de tokens protège ; les quotas d'abonnement ne sont pas observables.
- L'enveloppe réservée est `AI_DEFAULT_RESERVATION_TOKENS` (par appel) ; une réponse dépassant l'enveloppe est comptabilisée à son coût réel (dépassement possible d'un appel au maximum). Les tentatives internes de réparation JSON (`retry_attempts`) sont comptées dans les tokens rapportés, pas réservées séparément.
- Une réservation d'un processus interrompu reste « RESERVED » jusqu'à expiration du TTL (récupérée à la prochaine réservation de l'organisation).
- `use_runtime=True` n'est pas câblé côté endpoint (renvoie 409) ; le garde-fou est néanmoins appliqué si un planificateur est injecté.
