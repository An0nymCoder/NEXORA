# NEXORA — Phase 9 : Validation Staging & Environnements

**Date :** 2026-12-22  
**Disponibilité du staging :** **Aucun serveur de staging distant disponible** dans cet environnement ; les vérifications ont été exécutées sur la base de test isolée `nexora_test` + Redis DB 15 (backend) et sur `mock-api-server.mjs` (Playwright E2E).

---

## 1. Distinction explicite des résultats (Réel vs Simulé/Mock)

| Domaine | Mode d'exécution | Environnement | Résultat |
|---|---|---|---|
| Auth, Users, RBAC, Isolation multi-org | Intégration FastAPI + PostgreSQL réel (`nexora_test`) | Local isolé | **Validé** |
| Conversations Awa, Plans, Approbation/Rejet CEO | Intégration FastAPI + PostgreSQL réel (`nexora_test`), planner simulé | Local isolé | **Validé (planner simulé)** |
| Orchestration, Collaboration, EventOutbox, Workers | Intégration FastAPI + PostgreSQL réel (`nexora_test`) | Local isolé | **Validé** |
| SSE & Reconnexion | Intégration FastAPI + Redis DB 15 + Vitest | Local isolé | **Validé** |
| Virtual Headquarters E2E (Playwright) | Next.js 15 build/dev + `mock-api-server.mjs` | Local isolé | **Validé (mock API)** |
| E2E Playwright sur staging backend réel | — | Non disponible | **NON EXÉCUTÉ** (staging absent) |

---

## 2. Matrice de staging (Préparation)

| Étape de préparation staging | État | Action requise avant exécution |
|---|---|---|
| Base staging dédiée (`nexora_staging`) + `alembic upgrade head` | **Prêt (procédure)** | Provisionner base staging et exécuter `alembic upgrade head` |
| Redis staging dédié + `workers/outbox_worker.py` | **Prêt (procédure)** | Démarrer `outbox_worker.py` en daemon supervisé |
| Playwright E2E pointant vers `NEXORA_API_INTERNAL_URL` réel | **Prêt (config)** | Lancer `npm run test:e2e` sans `mock-api-server.mjs` après seed staging |
