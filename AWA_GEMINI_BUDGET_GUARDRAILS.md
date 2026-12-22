# NEXORA — Garde-Fous Budgétaires & Quotas (Premier Test Gemini d'Awa)

**Date :** 2026-12-22  
**Règle :** Aucun tarif ou quota Gemini n'est inventé.

---

## 1. Analyse du mécanisme `AiBudgetService`

- `AiBudgetService` (`apps/api/app/services/ai_budget_service.py`) verrouille atomiquement `AiBudgetAccount` (`SELECT ... FOR UPDATE`) avant chaque appel LLM.
- **Comportement USD (`AI_MONTHLY_BUDGET_USD > 0`)** : si `AI_MODEL_PRICING_JSON` ne contient pas de tarification explicite pour `antigravity:gemini-4-hydrogen-low`, `AiBudgetService.reserve()` bloque l'appel avec **HTTP 409 Conflict** pour éviter toute estimation arbitraire.
- **Comportement Tokens (`AI_MONTHLY_TOKEN_LIMIT > 0`)** : applique un plafond strict en tokens indépendamment de toute grille tarifaire USD, et bloque tout dépassement avec **HTTP 429 Too Many Requests**.

## 2. Budget et Plafond proposés pour le premier test Staging

| Paramètre | Valeur actuelle (`.env.staging`) | Valeur proposée pour le test | Justification |
|---|---|---|---|
| `AI_MONTHLY_BUDGET_USD` | `0.0` | **`0.0`** (ou grille officielle fournie par le CEO dans `AI_MODEL_PRICING_JSON`) | Ne pas inventer de tarif Gemini |
| `AI_MONTHLY_TOKEN_LIMIT` | `0` (`disabled`) | **`50000`** (50 000 tokens max) | Plafond strict couvrant ~5–10 tours de test avec marge |
| `AI_DEFAULT_RESERVATION_TOKENS` | `4096` | **`4096`** | Réservation atomique par appel avant exécution |
| `AI_RESERVATION_TTL_SECONDS` | `180` | **`180`** | Expiration automatique des réservations non soldées |
| `AI_MAX_CONVERSATION_TURNS` | `12` | **`6`** | Limite la longueur des conversations de test |
| `AI_PLANNER_TIMEOUT_SECONDS` | `60` | **`60`** | Timeout strict par appel |
| `AI_PLANNER_RETRY_ATTEMPTS` | `2` | **`1`** | Limite les retries coûteux lors du premier test |

## 3. Comptabilisation des tokens, coûts et erreurs
- Chaque appel crée une ligne `AiBudgetReservation` (`RESERVED` → `SETTLED` / `RELEASED` / `EXPIRED`).
- En cas d'erreur fournisseur (`TimeoutError`, `GatewayUnavailableError`, JSON invalide), `release_reservation()` libère les tokens réservés et journalise la raison masquée.
- `cost_status` reste `"unavailable"` tant qu'aucune grille officielle n'est fournie dans `AI_MODEL_PRICING_JSON` (ou `"known"` si le runtime remonte un coût réel).
