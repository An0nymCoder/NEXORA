# Conventions API et Temps Réel

## 1. API REST (`/api/v1`)

- **Préfixe unique** : `/api/v1/...`, documentation OpenAPI générée automatiquement par FastAPI.
- **Validation** : schémas Pydantic v2 stricts sur requêtes et réponses.
- **Idempotence** : en-tête `Idempotency-Key` obligatoire sur les commandes critiques (création de demande, lancement d'exécution, décision d'approbation).
- **Pagination et erreurs** : format d'erreur normalisé (`code`, `message`, `correlation_id`, `details`).

## 2. Ressources prévues (Phases 1 à 5)

- `/api/v1/health` (santé technique)
- `/api/v1/auth` (authentification CEO / utilisateurs)
- `/api/v1/organization` et `/api/v1/departments`
- `/api/v1/agents`
- `/api/v1/projects`, `/api/v1/requests`, `/api/v1/tasks`
- `/api/v1/approvals`
- `/api/v1/skills`
- `/api/v1/files` (métadonnées et URL signées)
- `/api/v1/events` et `/api/v1/events/stream` (SSE)
- `/api/v1/reports` et `/api/v1/settings/ai`

## 3. Temps réel via SSE (Server-Sent Events)

- Le serveur diffuse les événements métier unidirectionnels vers le frontend via **SSE** (`GET /api/v1/events/stream`).
- Chaque événement inclut `id`, `type`, `aggregate_type`, `aggregate_id`, `actor_id`, `correlation_id`, `created_at` et un `payload` expurgé de tout secret.
- La reprise après déconnexion s'appuie sur l'en-tête `Last-Event-ID` et un rattrapage via `GET /api/v1/events`.
- **WebSocket** est réservé en Phase 6 au canal bidirectionnel sécurisé (connexion sortante) du **Local Runtime Ubuntu**.
