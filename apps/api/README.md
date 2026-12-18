# `apps/api` — Backend FastAPI NEXORA

- **Stack cible (Phase 1+)** : Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy/Alembic, PostgreSQL, Redis, SSE.
- **Port local dédié** : `8100`.
- **Architecture** : monolithe modulaire exposant `/api/v1` et le flux temps réel `GET /api/v1/events/stream` (SSE).
- **Frontière de confiance** : valide toutes les entrées, authentifications, approbations et permissions avant de solliciter `core/`.
