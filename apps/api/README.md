# `apps/api` — Backend FastAPI NEXORA

- **Stack** : Python 3.12+, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 (async + `asyncpg`), Alembic, PostgreSQL, Redis (révocation JWT + Pub/Sub SSE), Argon2, PyJWT, Pytest, Ruff.
- **Port local dédié** : `8100` (`127.0.0.1`).
- **Endpoints Phases 1 à 3** :
  - `GET /api/v1/health`, `/api/v1/auth/*`
  - `/api/v1/organization/*`, `/api/v1/departments/*`, `/api/v1/agents/*`
  - `/api/v1/audit-logs`, `/api/v1/events`, `/api/v1/events/stream`
  - `/api/v1/conversations/*` (Awa : historique, analyse structurée `controlled_simulation`, dispatch de plan, rapport factuel)
  - `/api/v1/missions/*` (création, machine à états, délégation hiérarchique, dépendances DAG anti-cycle, logs et livrables)

## Commandes

```bash
# Depuis /home/an0nymcoder/Documents/NEXORA/apps/api
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100
.venv/bin/pytest -v
.venv/bin/ruff check app tests
```
