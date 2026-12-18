# Conventions API et Temps Réel

## 1. API REST (`/api/v1`)

- **Préfixe unique** : `/api/v1/...`, documentation OpenAPI générée automatiquement par FastAPI.
- **Validation** : schémas Pydantic v2 stricts sur requêtes et réponses.
- **Autorisation RBAC** : dépendance `require_permission(...)` sur chaque route protégée.
- **Pagination et erreurs** : format d'erreur normalisé (`detail`, `X-Correlation-ID`).

## 2. Ressources implémentées (Phases 1 et 2)

- `GET /api/v1/health` (santé technique PostgreSQL + Redis)
- `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout`
- `GET /api/v1/organization/overview`, `PATCH /api/v1/organization`
- `GET /api/v1/departments`, `GET /api/v1/departments/{id}`, `PATCH /api/v1/departments/{id}`, `DELETE /api/v1/departments/{id}`
- `GET /api/v1/agents`, `GET /api/v1/agents/{id}`, `PATCH /api/v1/agents/{id}`
- `GET /api/v1/audit-logs` (paginé et filtrable)
- `GET /api/v1/events` (rattrapage `since_sequence_id`) et `GET /api/v1/events/stream` (SSE)

## 3. Temps réel via SSE (Server-Sent Events)

- Le serveur persiste chaque événement dans PostgreSQL (`events` avec `sequence_id` monotone) puis le diffuse via **Redis Pub/Sub** (`nexora:events`) vers `GET /api/v1/events/stream`.
- Types d'événements supportés en Phase 2 : `organization.updated`, `department.updated`, `agent.updated`, `agent.status_changed`, `audit.created`, `system.health_changed`.
- La reprise après déconnexion utilise `Last-Event-ID` (ou `?last_event_id=`) et l'endpoint REST `GET /api/v1/events`.
- Côté navigateur, le proxy streaming Next.js `/api/events/stream` transmet le flux avec le cookie `httpOnly` sans exposer le JWT au JavaScript client.
