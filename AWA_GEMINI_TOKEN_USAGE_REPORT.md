# NEXORA — Rapport de Consommation de Tokens & Garde-Fous (Gemini Staging)

**Période :** `2026-12` (`nexora_staging`)  
**Plafond configuré :** `AI_MONTHLY_TOKEN_LIMIT=50000`, `AI_DEFAULT_RESERVATION_TOKENS=4096`, `AI_MONTHLY_BUDGET_USD=0.0`

---

## 1. Détail par appel (`ai_budget_reservations`)

| Scénario | Statut réservation | Réservé (tokens) | Réel (tokens) | Latence HTTP | `cost_status` |
|---|---|---|---|---|---|
| **TC-01** | `COMMITTED` | `4 096` | `19 834` | `16 583.8 ms` | `unavailable` |
| **TC-02** | `COMMITTED` | `4 096` | `12 358` | `8 001.4 ms` | `unavailable` |
| **TC-03** | `COMMITTED` | `4 096` | `20 398` | `21 427.0 ms` | `unavailable` |
| **TC-04** | **Bloqué (`429`)** | `0` | `0` | `30.3 ms` | — |
| **TC-05** | **Non exécuté** | `0` | `0` | — | — |

## 2. Synthèse `ai_budget_accounts` (`2026-12`)

- **Appels réels effectués :** `3`
- **Tokens d'entrée (`input_tokens`) :** `45 928`
- **Tokens de sortie (`output_tokens`) :** `6 662`
- **Total consommé (`spent_tokens`) :** **`52 590`** (`reserved_tokens = 0`)
- **Coût USD :** `None` (`cost_status = "unavailable"`, `unknown_cost_calls = 3` — aucun tarif inventé).

## 3. Observations techniques importantes

1. **Efficacité du blocage :** dès que `spent_tokens` (`52 590`) a dépassé `AI_MONTHLY_TOKEN_LIMIT` (`50 000`), `AiBudgetService` a bloqué `TC-04` en `30.3 ms` (`HTTP 429`), empêchant tout 4e appel Gemini.
2. **Volume par appel :** chaque appel de planification a consommé entre `12 358` et `20 398` tokens (moyenne `~17 530` tokens/appel), soit ~`4.3x` la réservation initiale de `4 096` tokens. Pour exécuter 5 appels complets en une campagne, un plafond minimal de `~100 000` tokens (ou une réduction du prompt système) est nécessaire.
3. **Rappel gouvernance :** le plafond de `50 000` tokens est un **plafond technique**, non une garantie financière en USD tant qu'aucune grille tarifaire officielle n'est configurée dans `AI_MODEL_PRICING_JSON`.
