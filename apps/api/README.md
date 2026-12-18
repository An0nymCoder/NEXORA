# `apps/api` — Backend FastAPI NEXORA

- **Stack** : Python 3.12+, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 (async + `asyncpg`), Alembic, PostgreSQL, Redis, Argon2 (`argon2-cffi`), JWT (`PyJWT`), Pytest, Ruff.
- **Port local dédié** : `8100` (`127.0.0.1`).
- **Endpoints Phase 1** :
  - `GET /api/v1/health` : santé API, PostgreSQL (`SELECT 1`) et Redis (`PING`).
  - `POST /api/v1/auth/login` : connexion email/mot de passe Argon2 -> JWT.
  - `GET /api/v1/auth/me` : profil et session JWT active (protégé).
  - `POST /api/v1/auth/logout` : révocation du JWT (`jti`) dans Redis + trace `audit_logs` (protégé).
  - `GET /api/v1/organization/overview` : organisation, 5 départements, 5 leads Phase 1 et décompte des 18 spécialistes Phase 2 désactivés (protégé).

## Commandes

```bash
# Depuis /home/an0nymcoder/Documents/NEXORA/apps/api
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100
.venv/bin/pytest -v
.venv/bin/ruff check app tests
```
