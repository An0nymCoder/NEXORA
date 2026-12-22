# NEXORA — Protocole d'Exécution du Premier Test Réel Gemini d'Awa

**Condition préalable absolue :** Autorisation explicite du CEO requise avant d'exécuter ce protocole. **Ne pas exécuter sans accord.**

---

## 1. Préparation de la fenêtre de test (Staging uniquement)

1. Vérifier que `nexora_dev` (`127.0.0.1:5442`) n'est pas ciblée et reste intacte.
2. Sauvegarder `nexora_staging` avant le test :
   ```bash
   set -a && source .env.staging && set +a
   PGPASSWORD="$STAGING_POSTGRES_PASSWORD" pg_dump -Fc -h 127.0.0.1 -p 5443 -U nexora_staging nexora_staging > /tmp/pre_gemini_test.dump
   ```
3. Mettre à jour **temporairement** `.env.staging` (après accord CEO) avec :
   - `ANTIGRAVITY_PLANNING_ENABLED=true`
   - `AI_MONTHLY_TOKEN_LIMIT=50000`
   - `AI_DEFAULT_RESERVATION_TOKENS=4096`
   - `AI_MAX_CONVERSATION_TURNS=6`
   - **Conserver impérativement :** `ANTIGRAVITY_RUNTIME_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`.
4. Redémarrer uniquement l'API staging (`127.0.0.1:8101`) avec `.env.staging` rechargé.

## 2. Exécution séquentielle des 5 cas de test (`AWA_GEMINI_TEST_CASES.md`)

1. Exécuter les cas **TC-01** (simple) à **TC-05** (missions dépendantes) via `POST /api/v1/awa/conversations` et `POST /api/v1/awa/conversations/{id}/messages` (avec `generate_plan=true` lorsque pertinent).
2. Après **chaque** appel, vérifier :
   - `GET /api/v1/awa/llm/status` : suivi des tokens consommés et réservations.
   - `auto_execution_enabled == False` sur chaque brouillon créé.
   - Aucune mission exécutée automatiquement (`ANTIGRAVITY_RUNTIME_ENABLED=false`).
   - Persistance en base (`conversations`, `conversation_messages`, `awa_plan_drafts`, `ai_budget_accounts`, `ai_budget_reservations`).
3. Tester l'approbation CEO (`POST /api/v1/awa/drafts/{id}/approve`) sur un plan généré et vérifier le rejet sur un autre (`/reject`).

## 3. Clôture immédiate du test

1. Repasser `ANTIGRAVITY_PLANNING_ENABLED=false` dans `.env.staging` et redémarrer l'API staging (`127.0.0.1:8101`).
2. Vérifier `GET /api/v1/awa/llm/status` → `planning_llm_enabled: false`.
3. Produire le rapport des résultats réels observés (tokens, latences, qualité JSON, anomalies).
