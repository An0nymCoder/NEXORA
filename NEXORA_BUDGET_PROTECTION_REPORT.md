# NEXORA — Rapport sur la Protection Budgétaire

Voir [NEXORA_AI_GATEWAY_FINAL_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/NEXORA_AI_GATEWAY_FINAL_REPORT.md) et [AWA_GEMINI_TOKEN_USAGE_REPORT.md](file:///home/an0nymcoder/Documents/NEXORA/AWA_GEMINI_TOKEN_USAGE_REPORT.md).

- **Réservation atomique PostgreSQL** : `SELECT ... FOR UPDATE` sur `ai_budget_accounts`.
- **Enveloppe dynamique** : `max(default, prompt_estimate, historical_max_tokens)`.
- **Expiration TTL** : `_expire_stale_reservations` libère automatiquement les réservations abandonnées après `AI_RESERVATION_TTL_SECONDS` (180s).
- **Blocage `HTTP 429`** : vérifié en conditions réelles (`TC-04`) et en tests de concurrence (`test_budget_concurrent_reservations_respect_atomic_cap`).
