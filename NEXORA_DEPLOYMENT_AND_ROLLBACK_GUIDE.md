# NEXORA — Guide de Déploiement et de Rollback

Voir [PHASE10_PROGRESSIVE_ACTIVATION.md](file:///home/an0nymcoder/Documents/NEXORA/docs/deployment/PHASE10_PROGRESSIVE_ACTIVATION.md) et [PHASE10_ROLLBACK_PROCEDURES.md](file:///home/an0nymcoder/Documents/NEXORA/docs/deployment/PHASE10_ROLLBACK_PROCEDURES.md).

- **Démarrage :** `./scripts/check_ports.sh`, `docker compose up -d postgres redis`, `alembic upgrade head`, `uvicorn app.main:app`, `python3 workers/outbox_worker.py`, `npm run start`.
- **Arrêt d'urgence :** `ANTIGRAVITY_RUNTIME_ENABLED=false`, `ANTIGRAVITY_PLANNING_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `POST /api/v1/execution/recovery/reconcile`, `pg_restore -c` / `alembic downgrade` si nécessaire.
