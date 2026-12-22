# NEXORA — Phase 10 : Procédures d'Arrêt, Sauvegarde, Restauration & Rollback

---

## 1. Démarrage & Arrêt normal
- **Démarrage** : `./scripts/check_ports.sh && docker compose up -d postgres redis`, `uvicorn app.main:app`, `python3 workers/outbox_worker.py`, `npm run start`.
- **Arrêt normal** : `SIGTERM` sur frontend, worker Outbox, API FastAPI, puis `docker compose down`.

## 2. Arrêt d'urgence & Désactivations unitaires
- **Arrêt d'urgence global** :
  1. Passer `ANTIGRAVITY_RUNTIME_ENABLED=false`, `ANTIGRAVITY_PLANNING_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`.
  2. Appeler `POST /api/v1/execution/recovery/reconcile` pour marquer les sessions actives en `FAILED` sans relance automatique.
  3. Terminer tout processus résiduel par `PGID` (`kill -TERM -<PGID>`).
- **Désactivation d'Awa** : `ANTIGRAVITY_PLANNING_ENABLED=false` (et `is_executable=False`).
- **Désactivation d'un responsable / spécialiste** : `PATCH /api/v1/agents/{id}` avec `is_executable=false` (et `is_enabled=false` pour un spécialiste).

## 3. Sauvegarde, Restauration & Rollback Base de Données
```bash
# Sauvegarde
pg_dump -Fc -U "$POSTGRES_USER" -h 127.0.0.1 -p 5442 "$POSTGRES_DB" > backup_$(date +%Y%m%d_%H%M%S).dump

# Rollback Alembic (ex. 0012 -> 0009)
cd apps/api && .venv/bin/alembic downgrade 20261219_0009

# Restauration complète
pg_restore -c -U "$POSTGRES_USER" -h 127.0.0.1 -p 5442 -d "$POSTGRES_DB" backup_YYYYMMDD_HHMMSS.dump
```
