# NEXORA — Phase 10 : Validation de l'Infrastructure & Dépendances

**Date :** 2026-12-22

---

## Matrice d'infrastructure (10.2)

| Composant | Rôle vérifié | État | Preuve |
|---|---|---|---|
| FastAPI (`apps/api`) | API REST + BFF contrats + RBAC | **VALIDÉ** | `pytest` complet |
| Next.js & BFF (`apps/web`) | SSR/Client + proxy `/api/*` | **VALIDÉ** | `typecheck`, `lint`, `vitest`, `build`, `playwright` |
| PostgreSQL (`pgvector`) | Source de vérité, 39 tables `0012` | **VALIDÉ** | `alembic check` (`nexora_test`) |
| Redis | Pub/Sub, révocation JWT, rate/budget | **VALIDÉ** | `test_auth.py`, `test_phase2_sse.py` |
| EventOutbox & Worker | `FOR UPDATE SKIP LOCKED`, retries, stuck check | **VALIDÉ** | `test_phase6_0_outbox.py`, `test_phase9_stabilization.py` |
| ProcessSupervisor & RuntimeManager | Cycle de vie, `PGID`, limites CPU/RAM/FD | **VALIDÉ (simulé)** | `test_phase6_1_to_6_4_engine.py`, `test_phase7_*` |
| Antigravity Adapter | `--sandbox --no-server --output-format stream-json` | **VALIDÉ (double contrôlé)** | `test_phase7_1_to_7_3_*` |
| Skill Manager | Allowlist, quarantaine, SHA-256 | **VALIDÉ (scripts bloqués)** | `test_phase4_2_skills.py`, `test_phase6_*` |
| AI Gateway | `antigravity` / `gemini-4-hydrogen-low` / `low` | **VALIDÉ (simulé)** | `test_phase4_4_awa_llm.py`, `test_phase7_*` |
| Awa Planning Service | Planification structurée, budgets, drafts | **VALIDÉ (simulé)** | `test_phase4_3_*`, `test_phase7_4_*` |
| SSE & Multi-org RBAC | `Last-Event-ID`, `assert_org_access`, `401`/`403` | **VALIDÉ** | `test_phase8_global_audit_and_perf.py` |
| Sandbox OS | `SandboxProfile`, `seccomp-nexora-runtime.json` | **VALIDÉ AVEC RÉSERVES** | `test_phase9_1_*` (conteneur non déployé) |
