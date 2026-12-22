# NEXORA — Validation de l'Architecture

- **Backend (`apps/api`)** : séparation nette `api/v1/endpoints` → `services` → `modules` → `repositories` → `database/models`. `import app.main` sans dépendance circulaire.
- **Frontend (`apps/web`)** : App Router Next.js 15 + BFF `/api/*` (`proxyToBackend`), hooks SSE (`useNexoraEvents`), Three.js isolé côté client (`ssr: false`).
- **Temps réel** : `EventRecord` + `EventOutbox` transactionnel → `workers/outbox_worker.py` → Redis Pub/Sub → SSE `/api/v1/events/stream`.
- **Aucune duplication de services, aucun microservice, aucun Temporal.**
