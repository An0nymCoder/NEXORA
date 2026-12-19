# Phase 5 — API, Modèle de Données, Permissions et Configuration

## 1. API REST Phase 5 (`/api/v1`)

Toutes les routes exigent un JWT valide et une permission RBAC vérifiée côté serveur
(`require_permission(...)`). Pagination standard `page` / `page_size` (1–100, défaut 25).
Les erreurs utilisent le format `{"detail": "..."}`.

### Orchestrations

| Méthode | Route | Permission | Description |
|---|---|---|---|
| GET | `/orchestrations` | `orchestration:read` | Liste paginée, filtres `status`, `mission_id` |
| POST | `/orchestrations` | `orchestration:write` | Initialise une orchestration idempotente |
| GET | `/orchestrations/mission/{mission_id}` | `orchestration:read` | Orchestration d'une mission racine |
| GET | `/orchestrations/{id}` | `orchestration:read` | Détail + tâches, vagues, compteurs |
| POST | `/orchestrations/{id}/recompute` | `orchestration:write` | Recalcul déterministe sans exécution |

Corps de création : `mission_id` (UUID), `strategy` (`dependency_wave`), `idempotency_key`
optionnel ; en-tête `Idempotency-Key` accepté en secours. Un rejeu renvoie `idempotent_replay=true`.

### Délégations / attributions

| Méthode | Route | Permission | Description |
|---|---|---|---|
| GET | `/assignments` | `delegation:read` | Liste paginée, filtres `mission_id`, `agent_id`, `status` |
| POST | `/assignments` | `delegation:write` | Attribue ou réattribue (201) |
| GET | `/assignments/missions/{mission_id}/history` | `delegation:read` | Historique complet de la mission |
| POST | `/assignments/missions/{mission_id}/reassign` | `delegation:write` | Réattribution explicite |
| POST | `/assignments/{id}/cancel` | `delegation:write` | Annule une attribution active (historique conservé) |

Corps : `mission_id`, `agent_slug`, `reason`, `ceo_approved`, `idempotency_key`. L'annulation
exige `reason`.

### Messages inter-agents

| Méthode | Route | Permission | Description |
|---|---|---|---|
| GET | `/messages` | `communication:read` | Liste paginée, filtres `mission_id`, `message_type`, `thread_key`, `sender_agent_id`, `recipient_agent_id`, `unread_only`, `status` |
| POST | `/messages` | `communication:write` | Envoie un message structuré informationnel (201) |
| GET | `/messages/conversations` | `communication:read` | Fils de discussion + compteurs non lus |
| POST | `/messages/{id}/read` | `communication:read` | Marque comme lu (idempotent) |

### Collaborations

| Méthode | Route | Permission | Description |
|---|---|---|---|
| GET | `/collaborations` | `communication:read` | Liste paginée, filtres `status`, `mission_id`, `target_agent_id`, `requester_agent_id` |
| POST | `/collaborations` | `collaboration:request` | Crée une demande de collaboration (201) |
| GET | `/collaborations/{id}` | `communication:read` | Détail + lien gouvernance |
| POST | `/collaborations/{id}/respond` | `collaboration:respond` | Réponse CEO `accept`/`reject` |

### Workflows

| Méthode | Route | Permission | Description |
|---|---|---|---|
| GET | `/workflows` | `workflow:read` | Liste paginée, filtres `status`, `mission_id` |
| GET | `/workflows/{id}` | `workflow:read` | Détail + étapes + transitions |
| GET | `/workflows/{id}/steps` | `workflow:read` | Étapes ordonnées (vague, parallélisme, dépendances) |
| GET | `/workflows/{id}/transitions` | `workflow:read` | Historique des transitions |
| POST | `/workflows/{id}/steps/{step_id}/transition` | `workflow:write` | Transition de préparation uniquement |

Corps de transition : `target_status` (chaîne libre), `reason`, `idempotency_key` optionnel.
Un état d'exécution (`IN_PROGRESS`, `COMPLETED`, `FAILED`) renvoie `409`.

### Gouvernance

| Méthode | Route | Permission | Description |
|---|---|---|---|
| GET | `/governance/requests` | `governance:read` | Liste paginée, filtres `status`, `request_type`, `mission_id` + `counts_by_status` |
| POST | `/governance/requests/{id}/decision` | `governance:approve` | Décision CEO `approve`/`reject` |
| POST | `/governance/missions/{mission_id}/block` | `governance:approve` | Blocage CEO (`blocked`) |
| POST | `/governance/missions/{mission_id}/unblock` | `governance:approve` | Déblocage CEO (`queued`, préparation) |
| POST | `/governance/missions/{mission_id}/cancel` | `governance:approve` | Annulation CEO (`cancelled`) |

`governance:approve` est en outre soumis au contrôle backend `_require_ceo` (rôle `ceo` ou
superuser, jamais une identité agent IA).

### Supervision

| Méthode | Route | Permission | Description |
|---|---|---|---|
| GET | `/supervision/overview` | `supervision:read` | Agrégats PostgreSQL, événements récents (CEO) |
| GET | `/supervision/agents` | `supervision:read` | 5 leads actifs + compteur 18 spécialistes désactivés |

### Codes de réponse notables

| Code | Signification Phase 5 |
|---|---|
| 200/201 | Succès (201 pour créations assignments/messages/collaborations) |
| 400 | Payload structuré interdit, auto-collaboration, auto-message |
| 403 | Permission RBAC absente, non-CEO, usurpation, spécialiste désactivé, hors organisation, changement inter-département non validé |
| 404 | Ressource inexistante |
| 409 | Mission non approuvée, cycle DAG, absence de lead, agent indisponible, skills non approuvés, transition interdite/état d'exécution, déblocage prématuré, ressource déjà traitée |
| 422 | Schéma invalide ou valeur de filtre invalide |

## 2. Routes BFF Next.js (same-origin)

Le frontend n'appelle jamais FastAPI directement depuis le navigateur : chaque route
`apps/web/src/app/api/**` utilise `proxyToBackend` (`src/lib/bff.ts`) avec le cookie de session
sécurisé et transmet les erreurs backend.

- `/api/supervision/overview`, `/api/supervision/agents`
- `/api/orchestrations`, `/api/orchestrations/[id]`, `/api/orchestrations/[id]/recompute`
- `/api/assignments`, `/api/assignments/[id]/cancel`,
  `/api/assignments/missions/[missionId]/reassign`,
  `/api/assignments/missions/[missionId]/history`
- `/api/messages`, `/api/messages/conversations`, `/api/messages/[id]/read`
- `/api/collaborations`, `/api/collaborations/[id]`, `/api/collaborations/[id]/respond`
- `/api/workflows`, `/api/workflows/[id]`,
  `/api/workflows/[id]/steps/[stepId]/transition`
- `/api/governance/requests`, `/api/governance/requests/[id]/decision`,
  `/api/governance/missions/[missionId]/{block,unblock,cancel}`

Pages protégées par le middleware : `/supervision`, `/collaboration`, `/workflows`,
`/governance`.

## 3. Modèle de données Phase 5

Migration : `apps/api/migrations/versions/20261219_0009_phase5_collaboration_orchestration.py`
(`revision=20261219_0009`, `down_revision=20261219_0008`). Downgrade supprime toutes les tables
et contraintes de la phase.

| Table | Rôle | Contraintes clés |
|---|---|---|
| `orchestrations` | En-tête d'orchestration par mission racine | `UNIQUE(mission_id)`, `UNIQUE(organization_id, idempotency_key)` |
| `orchestration_tasks` | Nœud mission préparé (vague, statut, agent, blocage) | `UNIQUE(orchestration_id, mission_id)` |
| `task_assignments` | Historique d'attributions | Index unique partiel un `ACTIVE` par mission, `UNIQUE(organization_id, idempotency_key)` |
| `agent_messages` | Messages structurés | `UNIQUE(organization_id, idempotency_key)`, CHECK expéditeur agent ou user |
| `collaboration_requests` | Demandes de collaboration gouvernées | `UNIQUE(organization_id, idempotency_key)` |
| `workflow_definitions` | Définition DAG immuable | `UNIQUE(orchestration_id)` |
| `workflow_instances` | Instance de préparation | `UNIQUE(orchestration_id)` |
| `workflow_steps` | Étape workflow (mission, vague, statut) | `UNIQUE(workflow_instance_id, mission_id)` |
| `workflow_transitions` | Audit immuable des transitions | `UNIQUE(workflow_instance_id, idempotency_key)` |
| `governance_requests` | Demandes/décisions CEO | `UNIQUE(organization_id, idempotency_key)` |
| `agent_activity_events` | Flux d'activité de supervision (non exécution) | Index org/agent/mission/date |

Toutes les tables portent `organization_id` (sauf étapes/transitions rattachées par leur
instance) et des clés étrangères `ON DELETE CASCADE` ou `SET NULL`/`RESTRICT` adaptées.
`TimestampMixin` fournit `created_at`/`updated_at` (selon table).

## 4. Permissions RBAC Phase 5

Ajoutées au bootstrap RBAC (`bootstrap_service.py`) :

| Code | Description | CEO | Member | AI Agent |
|---|---|---|---|---|
| `orchestration:read` | Consulter orchestrations | oui | oui | non |
| `orchestration:write` | Initialiser/recalculer | oui | non | non |
| `delegation:read` | Consulter attributions | oui | oui | non |
| `delegation:write` | Attribuer/réattribuer/annuler | oui | non | non |
| `communication:read` | Lire messages/collaborations | oui | oui | non |
| `communication:write` | Envoyer messages | oui | oui | non |
| `collaboration:request` | Créer collaboration | oui | oui | non |
| `collaboration:respond` | Répondre collaboration | oui | non | non |
| `collaboration:approve` | Approuver collaboration | oui | non | non |
| `workflow:read` | Consulter workflows | oui | oui | non |
| `workflow:write` | Transitions de préparation | oui | non | non |
| `governance:read` | Consulter gouvernance | oui | oui | non |
| `governance:approve` | Décider/agir (CEO) | oui | non | non |
| `supervision:read` | Supervision consolidée | oui | oui | non |

Notes :
- Le rôle `ceo` reçoit l'ensemble des permissions définies ; `member` reçoit uniquement les
  permissions de lecture, `communication:write` et `collaboration:request` ; `ai_agent` ne
  reçoit aucune permission (`get_user_permissions` retourne `set()`).
- L'isolation organisationnelle et le contrôle CEO sont **en plus** appliqués dans les
  services (`assert_org_access`, `_require_ceo`, `is_ceo_user`).
- Un membre non propriétaire de l'organisation par défaut `nexora` est refusé (`403`) sur
  la supervision et les ressources d'une autre organisation.

## 5. Configuration

Aucune nouvelle variable d'environnement n'est requise pour la Phase 5. Les valeurs suivantes
restent strictement inchangées et `false` :

```dotenv
ANTIGRAVITY_RUNTIME_ENABLED=false
ANTIGRAVITY_PLANNING_ENABLED=false
```

La Phase 5 réutilise `DATABASE_URL` (PostgreSQL, source de vérité), `REDIS_URL` (Pub/Sub SSE
uniquement) et la configuration JWT/session existante. Aucun réglage AppArmor, sysctl, OAuth,
téléchargement de modèle ou lancement de sous-processus n'est introduit.

## 6. Vérifications de non-régression et de sécurité

- Tests backend Phase 5 : orchestration/DAG/idempotence/reprise, délégation/spécialistes/skills,
  messages/usurpation/payload interdit, collaboration/gouvernance/audit, workflows/états
  d'exécution refusés, isolation organisationnelle, flags `false`, 18 spécialistes désactivés,
  absence d'endpoints `/execute`, identités IA sans permissions.
- Tests frontend Phase 5 : supervision/orchestration/attribution, messages/collaboration,
  workflows/transition, gouvernance/décision/action mission.
- Migration validée sur base isolée : `upgrade head` → `downgrade base` → `upgrade head` →
  `downgrade -1` → `upgrade head`.
