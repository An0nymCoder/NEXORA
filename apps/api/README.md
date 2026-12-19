# `apps/api` — Backend FastAPI NEXORA

- **Stack** : Python 3.12+, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 (async + `asyncpg`), Alembic, PostgreSQL, Redis (révocation JWT + Pub/Sub SSE), Argon2, PyJWT, Pytest, Ruff.
- **Port local dédié** : `8100` (`127.0.0.1`).
- **Endpoints Phases 1 à 4** :
  - `GET /api/v1/health`, `/api/v1/auth/*`
  - `/api/v1/organization/*`, `/api/v1/departments/*`, `/api/v1/agents/*`
  - `/api/v1/audit-logs`, `/api/v1/events`, `/api/v1/events/stream`
  - `/api/v1/conversations/*`, `/api/v1/awa/*`, `/api/v1/missions/*`
  - `/api/v1/runtime/status`, `/api/v1/skills/*`
- **Endpoints Phase 5** :
  - `/api/v1/orchestrations/*` (DAG déterministe, recalcul, tâches préparées)
  - `/api/v1/assignments/*` (attribution/réattribution/annulation/historique)
  - `/api/v1/messages/*`, `/api/v1/collaborations/*`
  - `/api/v1/workflows/*` (étapes, transitions de préparation uniquement, audit)
  - `/api/v1/governance/*` (décisions CEO, blocage/déblocage/annulation mission)
  - `/api/v1/supervision/overview`, `/api/v1/supervision/agents`
- **Documentation Phase 5** : `docs/architecture/PHASE5_ORCHESTRATION_COLLABORATION.md` et `docs/specifications/PHASE5_API_MODEL_PERMISSIONS.md`.

## Commandes

```bash
# Depuis /home/an0nymcoder/Documents/NEXORA/apps/api
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100
.venv/bin/pytest -v
.venv/bin/ruff check app tests
```
