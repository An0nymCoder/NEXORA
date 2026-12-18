# `apps/api` — Backend FastAPI NEXORA

- **Stack** : Python 3.12+, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 (async + `asyncpg`), Alembic, PostgreSQL, Redis (révocation JWT + Pub/Sub SSE), Argon2, PyJWT, Pytest, Ruff.
- **Port local dédié** : `8100` (`127.0.0.1`).
- **Endpoints Phases 1 & 2** :
  - `GET /api/v1/health` : santé API, PostgreSQL et Redis.
  - `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout`.
  - `GET /api/v1/organization/overview`, `PATCH /api/v1/organization`.
  - `GET /api/v1/departments`, `GET /api/v1/departments/{id}`, `PATCH /api/v1/departments/{id}`, `DELETE /api/v1/departments/{id}`.
  - `GET /api/v1/agents`, `GET /api/v1/agents/{id}`, `PATCH /api/v1/agents/{id}`.
  - `GET /api/v1/audit-logs` (paginé et filtrable).
  - `GET /api/v1/events` et `GET /api/v1/events/stream` (SSE + Redis Pub/Sub + `Last-Event-ID`).

## Commandes

```bash
# Depuis /home/an0nymcoder/Documents/NEXORA/apps/api
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100
.venv/bin/pytest -v
.venv/bin/ruff check app tests
```
