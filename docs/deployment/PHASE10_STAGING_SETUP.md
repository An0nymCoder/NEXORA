# NEXORA — Phase 10 : Préparation de l'Environnement de Staging

**Date :** 2026-12-22  
**Statut :** Configurations prêtes pour revue ; **aucun staging externe déployé** sans autorisation préalable.

---

## 1. Artefacts de configuration isolée produits

- **[docker-compose.staging.yml](file:///home/an0nymcoder/Documents/NEXORA/infrastructure/docker/docker-compose.staging.yml)** : services isolés `nexora-staging-postgres` (`127.0.0.1:5443`, `pgvector:pg16`, limite 1G / 1.5 CPU) et `nexora-staging-redis` (`127.0.0.1:6381`, `redis:7-alpine`, 256M).
- **[.env.staging.example](file:///home/an0nymcoder/Documents/NEXORA/.env.staging.example)** : `APP_ENV=staging`, ports dédiés (`8101`/`3201`/`5443`/`6381`), verrous `ANTIGRAVITY_PLANNING_ENABLED=false`, `ANTIGRAVITY_RUNTIME_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`.

---

## 2. Matrice de staging

| Composant | Isolation | Port / Chemin | État | Preuve |
|---|---|---|---|---|
| PostgreSQL Staging | Base dédiée `nexora_staging` | `127.0.0.1:5443` | **Prêt (config)** | `docker-compose.staging.yml` |
| Redis Staging | Instance dédiée | `127.0.0.1:6381` | **Prêt (config)** | `docker-compose.staging.yml` |
| Backend FastAPI + Migrations | `alembic upgrade head` (`20261220_0012`) | `127.0.0.1:8101` | **Prêt (config)** | `.env.staging.example` |
| Outbox Worker | `workers/outbox_worker.py` | Processus dédié | **Prêt** | `test_phase9_stabilization.py` |
| Frontend Next.js + BFF | Build production + `NEXORA_API_INTERNAL_URL` | `127.0.0.1:3201` | **Prêt** | `npm run build` |
| Sauvegarde / Restauration | `pg_dump -Fc` / `pg_restore -c` | Hors `nexora_dev` | **Prêt (procédure)** | `PHASE10_ROLLBACK_PROCEDURES.md` |
