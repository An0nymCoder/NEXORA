# NEXORA — Rapport de Non-Régression Globale

**Date :** 2026-12-22  
**Exécuté après la dernière modification de code** (`ai_budget_service.py`, `awa_planning_service.py`, `test_final_budget_and_e2e.py`).

---

| Suite | Commande | Résultat exact |
|---|---|---|
| **Ruff (`apps/api`)** | `.venv/bin/ruff check .` | **All checks passed!** (0 erreur) |
| **Pytest complet (`apps/api`)** | `.venv/bin/pytest -q` | **130 passed, 1 skipped** (0 failed, 75.09s) |
| **TypeScript (`apps/web`)** | `npm run typecheck` | **0 erreur** (`tsc --noEmit`) |
| **ESLint (`apps/web`)** | `npm run lint` | **No ESLint warnings or errors** |
| **Vitest (`apps/web`)** | `npm test` | **14 test files passed, 31 tests passed** (10.39s) |
| **Next.js Build (`apps/web`)** | `npm run build` | **Compiled successfully** (48/48 pages) |
| **Playwright E2E (`apps/web`)** | `npm run test:e2e` | **5 passed** (44.5s, sur `mock-api-server.mjs`) |
| **Staging live (`127.0.0.1:8101` / `3201`)** | Checks HTTP/BFF/SSE/Outbox/Backup/Restore | **Passé** (`nexora_staging` en `20261220_0012`, `28` events publiés) |
| **Tests Gemini réels (`TC-01..03`)** | `POST /api/v1/awa/conversations` | **3/3 réussis** (`TC-04` bloqué `429`, `TC-05` non exécuté) |
| **Tests non exécutés** | `agy -p` réel, scripts skills réels, `TC-04`/`TC-05` réels, pentest externe | **NON EXÉCUTÉS** (verrouillés / en attente CEO) |
