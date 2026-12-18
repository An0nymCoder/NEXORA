# 11 — API et temps réel

## 1. Principes API
- API REST versionnée sous `/api/v1`.
- Authentification centralisée.
- Validation stricte des entrées et pagination.
- Erreurs normalisées.
- Idempotency-Key pour les commandes qui créent ou déclenchent des exécutions.
- Documentation OpenAPI générée depuis le backend.

## 2. Ressources initiales
- `/auth`
- `/organization`
- `/departments`
- `/agents`
- `/projects`
- `/workflows`
- `/tasks`
- `/approvals`
- `/skills`
- `/files`
- `/reports`
- `/events`
- `/settings/ai`

## 3. Exemples de commandes
- `POST /api/v1/requests` : soumettre un objectif à Awa.
- `POST /api/v1/plans/{id}/approve` : approuver un plan.
- `POST /api/v1/tasks/{id}/cancel` : annuler une mission.
- `POST /api/v1/approvals/{id}/decision` : approuver ou refuser une action.
- `GET /api/v1/agents/{id}/activity` : consulter l'activité d'un agent.

Les endpoints sont indicatifs ; leurs contrats seront définis avec les cas d'usage du MVP.

## 4. Temps réel
WebSocket ou SSE pour diffuser :
- mission créée / statut modifié ;
- agent occupé / disponible ;
- progression d'exécution ;
- demande d'approbation ;
- nouveau livrable ;
- alerte et erreur.

## 5. Événements
Chaque événement contient un type, un identifiant, un horodatage, un agrégat, un acteur et un identifiant de corrélation. Les clients doivent pouvoir se resynchroniser via une API de lecture si la connexion est interrompue.
