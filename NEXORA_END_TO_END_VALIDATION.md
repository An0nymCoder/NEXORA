# NEXORA — Validation de Bout en Bout

- **Parcours 17 étapes (Section M, simulé)** : validé par `test_full_end_to_end_17_step_simulated_governance_lifecycle` (CEO → Awa → Plan → Approbation CEO → Missions → Livrable validé → Supervision).
- **Scénarios A–G (Phase 7.9)** : validés par `test_phase7_9_e2e_scenarios.py`.
- **Staging live (BFF + API + Worker + SSE + Awa simulé + 3 appels réels Gemini `TC-01..03`)** : validé sur `127.0.0.1:8101` / `3201` / `5443` / `6381`.
- **Playwright E2E (`5/5`)** : validé contre `mock-api-server.mjs`.
