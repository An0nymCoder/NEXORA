# NEXORA — Phase 7 : Gemini Integration & AI Gateway

**Configuration cible validée :**
- **Provider :** `antigravity` (`AWA_PLANNER_PROVIDER=antigravity`)
- **Model :** `gemini-4-hydrogen-low` (`AWA_PLANNER_MODEL=gemini-4-hydrogen-low`)
- **Effort :** `low` (`AWA_PLANNER_EFFORT=low`)
- **Appels réels :** **Verrouillés** (`ANTIGRAVITY_PLANNING_ENABLED=false`)

---

## 1. Architecture de l'adaptateur Gemini (`AntigravityGatewayAdapter`)

- **Port agnostique** : `LlmGatewayPort` (`apps/api/app/modules/ai_gateway/port.py`).
- **Sérialisation / Désérialisation** : `extract_json_object()` (`apps/api/app/modules/ai_gateway/adapters.py`) extrait les objets JSON directs ou entourés de blocs Markdown ```` ```json ... ``` ```` et rejette toute réponse non-JSON avec `GatewayInvalidOutputError`.
- **Retries & Réparation JSON** : en cas de JSON invalide ou incomplet, `AntigravityGatewayAdapter` réessaie jusqu'à `retry_attempts` avec une instruction `json_repair_instruction`.
- **Mapping des erreurs fournisseur** :
  - `RUNTIME_TIMEOUT` / `timed_out` → `GatewayTimeoutError` (HTTP 504, retryable)
  - `OUTPUT_LIMIT_EXCEEDED` / limite tokens → `GatewayTokenLimitError` (HTTP 502, non retryable)
  - `PROCESS_SPAWN_FAILED` / binaire absent → `GatewayUnavailableError` (HTTP 503, non retryable)
  - Erreurs réseau / 429 / 503 → `GatewayNetworkError` (HTTP 502, retryable)
- **Absence de fallback non autorisé** :
  - Lorsque `ANTIGRAVITY_PLANNING_ENABLED=false` et que le runtime n'est pas simulé, `AntigravityGatewayAdapter` lève `GatewayUnavailableError` sans jamais basculer silencieusement vers Ollama ou un autre fournisseur.
  - `AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE=False` empêche tout contournement côté client.
- **Budgets & Comptabilisation des tokens** :
  - `AiBudgetService` (`apps/api/app/services/ai_budget_service.py`) réserve atomiquement l'enveloppe (`FOR UPDATE` PostgreSQL) et bloque (`HTTP 429` sur plafond tokens, `HTTP 409` si budget USD actif sans tarification configurée).
  - `resolve_usage_cost()` distingue `known`, `estimated`, `local_free` et `unavailable`.

---

## 2. Tests simulés exécutés

Couvert dans `apps/api/tests/test_phase7_1_to_7_3_readiness_runtime_gateway.py` et `apps/api/tests/test_phase4_4_awa_llm.py` avec doubles contrôlés (`_ControlledRuntimeDouble`, `FakeAgentRuntime`).
