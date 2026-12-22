# NEXORA — Rapport Final AI Gateway & Protection Budgétaire

**Correction prioritaire réalisée (Section B) :**
- **Problème initial :** lors du premier test Gemini (`AI_MONTHLY_TOKEN_LIMIT=50000`, `AI_DEFAULT_RESERVATION_TOKENS=4096`), 3 appels ont consommé `52 590` tokens (~17 530 tokens/appel) avant le blocage `429` sur `TC-04`.
- **Solution implémentée (`apps/api/app/services/ai_budget_service.py` & `awa_planning_service.py`) :**
  1. `AiBudgetService.reserve()` accepte `estimated_tokens` (calculé depuis la taille du prompt + contexte + 4096 tokens de sortie dans `AwaPlanningService`).
  2. `_historical_max_tokens()` relève le maximum réel observé (`COMMITTED`) pour le même couple `(organization_id, period_month, provider, model)`.
  3. La réservation effective vaut `max(AI_DEFAULT_RESERVATION_TOKENS, estimated_tokens, historical_max)` sous verrou PostgreSQL `SELECT ... FOR UPDATE`.
  4. `commit_reservation()` trace `reserved_tokens` et `overrun_tokens` dans `AuditLog`.
- **Preuve :** `test_budget_prevents_50k_overshoot_via_historical_high_watermark` bloque le 3e appel (`HTTP 429`) à `32 192` tokens, et `test_budget_concurrent_reservations_respect_atomic_cap` garantit qu'un seul appel parallèle passe (`[201, 429]`).
- **Rappel :** `AI_MONTHLY_BUDGET_USD=0.0` signifie que la protection USD est désactivée (aucun tarif inventé) ; seul `AI_MONTHLY_TOKEN_LIMIT` protège en tokens.
