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

## 4. Phase 4.5 — Conventions complémentaires

- **Contrôle d'accès conversation** : `POST /api/v1/awa/analyze` avec `conversation_id` renvoie `404` (corps identique) si la conversation n'existe pas, appartient à un tiers ou à une autre organisation.
- **Codes budgétaires** (`POST /awa/conversations`, `POST /awa/conversations/{id}/messages`) : `429` budget USD ou limite de tokens atteints ; `409` budget USD actif sans tarification fiable pour le modèle ; `403` override fournisseur/modèle/effort non autorisé ; `502/503/504` erreurs fournisseur (la réservation est alors libérée).
- **`GET /awa/llm/status`** : ajoute `monthly_token_limit`, `budget_protection` (`disabled|usd|tokens|usd+tokens`), `client_override_allowed` et `monthly_usage` (`period_month`, `total_tokens`, `reserved_tokens`, `reserved_usd`, `estimated_cost_usd` — `null` si indisponible —, `cost_status` ∈ `no_usage|local_free|known|estimated|partial|unavailable`, `unknown_cost_calls`).
- **Brouillons** : les sous-tâches portent `depends_on_mission_indices` (missions principales externes) en plus de `depends_on_indices` (frères). `POST /awa/drafts/{id}/approve` renvoie `409` pour un graphe incohérent, sans créer de mission.

## 5. Phase 5 — Collaboration, Orchestration, Workflows & Gouvernance

- **Ressources** : `/api/v1/orchestrations`, `/api/v1/assignments`, `/api/v1/messages`,
  `/api/v1/collaborations`, `/api/v1/workflows`, `/api/v1/governance`, `/api/v1/supervision`.
- **Idempotence** : `idempotency_key` en corps JSON (et en-tête `Idempotency-Key` pour
  `POST /orchestrations`). Les rejeux ne dupliquent ni orchestration, ni attribution, ni
  message, ni collaboration, ni transition de workflow.
- **Erreurs métier** :
  - `409` : mission non approuvée, cycle DAG, absence de lead, agent indisponible, skills non
    approuvés, déblocage prématuré, ressource déjà traitée, **état d'exécution ciblé**
    (`IN_PROGRESS`, `COMPLETED`, `FAILED`).
  - `403` : permission absente, action non-CEO, usurpation d'agent, spécialiste désactivé,
    changement inter-département sans validation CEO, ressource d'une autre organisation.
  - `400` : payload structuré contenant une clé interdite (permissions, rôles, exécution...).
- **Temps réel Phase 5** : `orchestration.created`, `orchestration.updated`, `task.assigned`,
  `task.reassigned`, `task.ready`, `task.blocked`, `collaboration.requested`,
  `collaboration.accepted`, `collaboration.rejected`, `agent.message.created`,
  `workflow.created`, `workflow.blocked`, `workflow.transitioned`,
  `governance.approval_required`, `governance.approved`, `governance.rejected`,
  `mission.cancelled`.
- **Documentation détaillée** :
  `docs/architecture/PHASE5_ORCHESTRATION_COLLABORATION.md` et
  `docs/specifications/PHASE5_API_MODEL_PERMISSIONS.md`.
