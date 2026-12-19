# Conventions API et Temps Réel

## 1. API REST (`/api/v1`)

- **Préfixe unique** : `/api/v1/...`, documentation OpenAPI générée automatiquement par FastAPI.
- **Validation** : schémas Pydantic v2 stricts sur requêtes et réponses.
- **Autorisation RBAC** : dépendance `require_permission(...)` sur chaque route protégée.
- **Pagination et erreurs** : format d'erreur normalisé (`detail`, `X-Correlation-ID`).

## 2. Ressources implémentées (Phases 1 à 4)

- `GET /api/v1/health` (santé technique PostgreSQL + Redis)
- `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout`
- `GET /api/v1/organization/overview`, `PATCH /api/v1/organization`
- `GET /api/v1/departments`, `GET /api/v1/departments/{id}`, `PATCH /api/v1/departments/{id}`, `DELETE /api/v1/departments/{id}`
- `GET /api/v1/agents`, `GET /api/v1/agents/{id}`, `PATCH /api/v1/agents/{id}`
- `GET /api/v1/audit-logs` (paginé et filtrable)
- `GET /api/v1/events` et `GET /api/v1/events/stream` (SSE)
- **Phase 3 — Awa & Missions** :
  - `GET /api/v1/conversations`, `POST /api/v1/conversations`, `GET /api/v1/conversations/{id}`
  - `POST /api/v1/conversations/{id}/messages`, `POST /api/v1/conversations/{id}/dispatch-plan`, `GET /api/v1/conversations/{id}/report`
  - `GET /api/v1/missions`, `POST /api/v1/missions`, `GET /api/v1/missions/{id}`
  - `POST /api/v1/missions/{id}/transition`, `POST /api/v1/missions/{id}/delegate`, `POST /api/v1/missions/{id}/logs`, `POST /api/v1/missions/{id}/dependencies`
- **Phase 4 — Runtime, Skill Manager, Planification Awa & AI Gateway** :
  - `GET /api/v1/runtime/status`, `GET /api/v1/runtime/sessions`
  - `GET /api/v1/skills`, `POST /api/v1/skills/discover`, `POST /api/v1/skills/import`, `GET /api/v1/skills/{id}`
  - `POST /api/v1/skills/{id}/analyze`, `POST /api/v1/skills/{id}/submit-review`, `POST /api/v1/skills/{id}/approve`, `POST /api/v1/skills/{id}/reject`, `POST /api/v1/skills/{id}/disable`, `POST /api/v1/skills/{id}/reactivate`
  - `GET /api/v1/skills/missions/{mission_id}`, `POST /api/v1/skills/missions/{mission_id}/select`
  - `GET /api/v1/awa/llm/status`, `GET /api/v1/awa/conversations`, `POST /api/v1/awa/conversations`, `GET /api/v1/awa/conversations/{id}`, `POST /api/v1/awa/conversations/{id}/messages`
  - `POST /api/v1/awa/analyze`, `GET /api/v1/awa/drafts`, `GET /api/v1/awa/drafts/{id}`, `POST /api/v1/awa/drafts/{id}/approve`, `POST /api/v1/awa/drafts/{id}/reject`

## 3. Temps réel via SSE (Server-Sent Events)

- Le serveur persiste chaque événement dans PostgreSQL (`events` avec `sequence_id` monotone) puis le diffuse via **Redis Pub/Sub** (`nexora:events`) vers `GET /api/v1/events/stream`.
- Types d'événements supportés :
  - Phase 2 : `organization.updated`, `department.updated`, `agent.updated`, `agent.status_changed`, `audit.created`, `system.health_changed`.
  - Phase 3 : `conversation.message_created`, `mission.created`, `mission.updated`, `mission.status_changed`, `mission.delegated`, `mission.report_generated`.
  - Phase 4 : `runtime.*`, `skill.imported`, `skill.analyzed`, `skill.status_changed`, `skill.distributed`, `awa.plan_created`, `awa.draft_approved`, `awa.draft_rejected`, `awa.conversation_turn`.
- Reprise après déconnexion via `Last-Event-ID` et `GET /api/v1/events`.
