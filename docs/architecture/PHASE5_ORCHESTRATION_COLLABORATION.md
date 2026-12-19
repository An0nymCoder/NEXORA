# Phase 5 — Collaboration, Orchestration, Délégation, Workflows et Gouvernance

> **Frontière de phase** : la Phase 5 prépare, structure, attribue, suit et gouverne le travail.
> Elle **n'exécute jamais** d'agent, de skill, de mission ou de runtime. `READY` signifie
> « prêt pour une future exécution Phase 6 », jamais « exécuté ». PostgreSQL reste la source de
> vérité ; Redis Pub/Sub ne sert qu'à la diffusion des événements et au flux SSE.

## 1. Architecture d'ensemble

La Phase 5 reste dans le **monolithe modulaire** FastAPI + Next.js. Aucun microservice, aucun
Temporal, aucun worker d'exécution n'est introduit.

| Couche | Emplacement | Responsabilité |
|---|---|---|
| Domaine Phase 5 | `apps/api/app/modules/phase5/` | Constantes, états, DAG déterministe, machine de workflow, contrôle d'accès organisationnel |
| Modèles | `apps/api/app/database/models/collaboration.py` | 11 tables Phase 5 persistées dans PostgreSQL |
| Schémas | `apps/api/app/schemas/phase5.py` | Contrats Pydantic v2 stricts |
| Services | `apps/api/app/services/*_service.py` | Orchestration, délégation, communication, collaboration, workflow, gouvernance, supervision |
| Endpoints | `apps/api/app/api/v1/endpoints/` | Routes `/api/v1` protégées par RBAC (`require_permission(...)`) |
| Migration | `migrations/versions/20261219_0009_phase5_collaboration_orchestration.py` | Upgrade/downgrade réversible |
| Frontend | `apps/web/src/app/{supervision,collaboration,workflows,governance}/` | 4 pages Next.js + routes BFF proxy |
| Vues | `apps/web/src/components/{Supervision,Collaboration,Workflows,Governance}View.tsx` | Appels API réels, états chargement/erreur/notice, SSE |
| BFF | `apps/web/src/lib/bff.ts` + `apps/web/src/app/api/**` | Proxy same-origin vers FastAPI via cookie de session sécurisé |

### Principes transverses

- **Persistance d'abord** : chaque décision/transition est validée et commitée en PostgreSQL
  avant toute publication d'événement Redis.
- **Auditabilité** : chaque action sensible produit une ligne `audit_logs`, un événement
  persistant (`events`) et, pour les agents concernés, une ligne `agent_activity_events`.
- **Idempotence** : les créations/transitions acceptent une clé d'idempotence (corps JSON et,
  pour `POST /orchestrations`, en-tête `Idempotency-Key`).
- **Isolation organisationnelle** : le CEO/superuser accède à toutes les organisations ; les
  autres utilisateurs ne voient que les organisations dont ils sont propriétaires. Une ressource
  hors organisation renvoie `403`.
- **DDL réversible** : la migration `20261219_0009` crée les tables, contraintes, index et
  clés étrangères, et les supprime intégralement au downgrade.

## 2. Orchestration déterministe

Service : `OrchestrationService` (`orchestration_service.py`).
Module de planification : `orchestrator.py` (`build_deterministic_dag`, `collect_mission_subtree`).

### Cycle de vie

1. Le CEO initialise une orchestration sur une **mission racine approuvée**.
2. Le service collecte récursivement la mission racine et toutes ses sous-missions de la même
   organisation, puis charge les arêtes `MissionDependency`.
3. `build_deterministic_dag` applique l'algorithme de Kahn avec file triée par
   `(created_at, uuid)` et calcule :
   - `wave = 1 + max(wave des dépendances internes)` ;
   - `is_parallel = true` si plusieurs nœuds partagent la même vague ;
   - `dependency_ids` (internes) et `external_dependency_ids` (hors sous-arbre).
4. Un cycle lève `ValueError`, converti en `409 Conflict` avec audit de refus.
5. Une **tâche d'orchestration** (`orchestration_tasks`) et une **instance de workflow**
   (`workflow_instances`) sont créées pour chaque nœud, avec suivi des vagues et des compteurs.
6. `OrchestrationService` réutilise **une seule fonction** de calcul d'état agrégé,
   `compute_orchestration_status()` définie dans `orchestrator.py`.

### Règles et garanties

- **Mission unique** : contrainte `UNIQUE(mission_id)` sur `orchestrations` ; réinitialiser une
  mission existante renvoie l'orchestration existante avec `idempotent_replay=true`.
- **Idempotence** : contrainte `UNIQUE(organization_id, idempotency_key)` ; une clé réutilisée
  pour une autre mission renvoie `409`.
- **Prérequis** : mission non approuvée (`draft`, `awaiting_approval`, `cancelled`, `failed`, ou
  approbation CEO requise sans preuve d'approbation) → `409`. Absence de responsable lead
  Phase 1 actif et disponible dans le département → `409`.
- **Recalcul déterministe** : `POST /orchestrations/{id}/recompute` réévalue les dépendances et
  l'éligibilité à partir de PostgreSQL, sans jamais lancer de tâche.
- **États d'exécution** : les colonnes `completed_count`, `failed_count`, etc. reflètent des
  faits persistés hérités ; aucun endpoint Phase 5 ne déclenche `IN_PROGRESS`, `COMPLETED` ou
  `FAILED`.

## 3. Délégation contrôlée

Service : `DelegationService` (`delegation_service.py`).
Politique héritée : `validate_delegation_target` (`modules/orchestration/delegation_policy.py`).

- Seuls les **5 leads Phase 1** (`awa`, `moussa`, `fatou`, `aminata`, `cheikh`), activés,
  non exécutables, disponibles et rattachés au bon département peuvent être attributaires.
- Les **18 spécialistes Phase 2** restent désactivés et ne sont jamais activés. Une tentative
  d'attribution vers un spécialiste renvoie `403` (la validation de cible s'exécute avant les
  contrôles de disponibilité).
- Un lead indisponible (`offline`, `disabled`, `suspended`, `unavailable`, `maintenance`) ou
  sans responsabilités déclarées renvoie `409`.
- Les skills sélectionnés par la mission doivent être `APPROVED` et non marqués modifiés
  (`source_modified_detected`), sinon `409`.
- **Un seul `ACTIVE` par mission** (index unique partiel PostgreSQL
  `uq_task_assignments_active_mission`). L'historique est conservé (`REASSIGNED`, `CANCELLED`).
- **Changement inter-département** : exige `ceo_approved=true` **et** un acteur CEO, sinon
  `403` avec audit de refus.
- `POST /assignments` attribue ou réattribue ; `POST /assignments/missions/{id}/reassign`
  réattribue explicitement ; `POST /assignments/{id}/cancel` clôt l'attribution active.
- La mission et la tâche d'orchestration synchronisent leur agent assigné ; la réattribution
  annule l'ancienne ligne et en crée une nouvelle.

## 4. Communication inter-agents

Service : `CommunicationService` (`communication_service.py`).

- Messages structurés persistés (`agent_messages`) avec 12 types normalisés :
  `INFORMATION_REQUEST`, `INFORMATION_RESPONSE`, `COLLABORATION_REQUEST`,
  `COLLABORATION_RESPONSE`, `TASK_NOTIFICATION`, `DEPENDENCY_NOTIFICATION`,
  `DELIVERABLE_HANDOFF`, `BLOCKER_REPORT`, `PROGRESS_REPORT`, `APPROVAL_REQUEST`,
  `APPROVAL_RESPONSE`, `SYSTEM_NOTIFICATION`.
- **Payload informationnel uniquement** : une liste noire de clés interdit toute tentative de
  transport de permissions, rôles, activation d'agent, exécution, `antigravity`,
  `ceo_approval`, `approve`, etc. Toute clé interdite renvoie `400` et audite le refus.
- **Usurpation** : un utilisateur non CEO ne peut pas écrire au nom d'un agent (`403`). Seul
  le CEO peut cibler un autre utilisateur destinataire.
- **Agents autorisés** : émetteur lead Phase 1 activé ; destinataire agent Phase 1 activé.
  Un spécialiste désactivé est refusé (`403`). Auto-message agent refusé (`400`).
- **Fil de discussion** (`thread_key`) :
  - direct agent→agent : `direct:{agentA}:{agentB}` (participants triés) ;
  - utilisateur→agent : `direct:user:{userId}:agent:{agentSlug}` ;
  - agent→mission : `mission:{missionId}:agent:{agentSlug}` ;
  - sinon : `mission:{missionId}`.
- **Lecture idempotente** : `POST /messages/{id}/read` passe `SENT` → `READ`, horodate
  `read_at`, et renvoie `marked_read=false` si déjà lu. Seuls l'expéditeur, le destinataire ou
  les lecteurs globaux (CEO) peuvent lire ; sinon `403`.
- **Idempotence d'envoi** : `UNIQUE(organization_id, idempotency_key)`.

## 5. Demandes de collaboration

Service : `CollaborationService` (`collaboration_service.py`).

- Création par un lead Phase 1 activé vers un autre lead activé de la même organisation ;
  l'auto-collaboration est refusée (`400`).
- La création produit automatiquement un message `COLLABORATION_REQUEST` dans le fil.
- **Approbation CEO obligatoire** si `requires_ceo_approval=true` **ou** si les agents
  appartiennent à des départements différents. Dans ce cas :
  - `approval_status=PENDING` ;
  - une `GovernanceRequest` de type `COLLABORATION_APPROVAL` est créée ;
  - l'événement `governance.approval_required` est publié.
- Sinon `approval_status=NOT_REQUIRED`.
- **Réponse** (`accept`/`reject`) : seul le CEO peut enregistrer une réponse en Phase 5 (`403`
  sinon). Une collaboration déjà traitée renvoie `409`. Une acceptation avec validation CEO
  requise n'est possible que si `approval_status=APPROVED`, sinon `409`.
- La réponse crée un message `COLLABORATION_RESPONSE` et met à jour `status`
  (`ACCEPTED`/`REJECTED`), `decided_by_user_id`, `decision_reason`, `responded_at`.

## 6. Workflows de préparation

Service : `WorkflowService` (`workflow_service.py`).
Modules : `workflow_builder.py`, `workflow_machine.py`.

- Chaque orchestration génère une **définition immuable** (`workflow_definitions`) et une
  **instance** (`workflow_instances`) dont les étapes (`workflow_steps`) reproduisent les
  vagues, séquences, parallélisme et dépendances du DAG.
- **États de préparation accessibles** : `PENDING_ASSIGNMENT`, `ASSIGNED`, `BLOCKED`,
  `READY`, `AWAITING_APPROVAL`, `CANCELLED`.
- **États d'exécution interdits** : `IN_PROGRESS`, `COMPLETED`, `FAILED` renvoient toujours
  `409` avec mention explicite de la Phase 5. `WorkflowStepTransitionRequest.target_status`
  reste une chaîne libre pour que le refus soit un `409` métier explicite (et non une `422`
  de schéma).
- Matrice de transitions de préparation (`ALLOWED_PREPARATION_TRANSITIONS`) :
  - `PENDING_ASSIGNMENT` → `ASSIGNED`, `BLOCKED`, `AWAITING_APPROVAL`, `CANCELLED` ;
  - `ASSIGNED` → `READY`, `BLOCKED`, `AWAITING_APPROVAL`, `CANCELLED` ;
  - `BLOCKED` → `PENDING_ASSIGNMENT`, `ASSIGNED`, `READY`, `AWAITING_APPROVAL`, `CANCELLED` ;
  - `AWAITING_APPROVAL` → `ASSIGNED`, `BLOCKED`, `READY`, `CANCELLED` ;
  - `READY` → `ASSIGNED`, `BLOCKED`, `AWAITING_APPROVAL`, `CANCELLED` ;
  - `CANCELLED` et les états d'exécution sont terminaux.
- **Garde READY** : impossible tant que toutes les dépendances ne sont pas `COMPLETED`
  (message « déblocage prématuré empêché », `409`).
- **Idempotence** : contrainte `UNIQUE(workflow_instance_id, idempotency_key)` sur les
  transitions ; un rejeu renvoie la même transition sans doublon.
- Toute transition est historisée dans `workflow_transitions` (acteur, raison, déclencheur,
  détails) et synchronisée avec la tâche d'orchestration et la mission.

## 7. Gouvernance CEO

Service : `GovernanceService` (`governance_service.py`).

- **Autorité exclusive** : seul un acteur de rôle `ceo` ou superuser peut décider d'une
  demande ou agir sur une mission. Une identité `ai_agent` / `agent` / `service_agent` est
  toujours refusée (`403`), même avec un rôle RBAC forgé.
- **Types de demandes** : `COLLABORATION_APPROVAL`, `REASSIGNMENT`, `MISSION_BLOCK`,
  `MISSION_UNBLOCK`, `MISSION_CANCEL`.
- **Décision** (`approve`/`reject`) : uniquement sur une demande `PENDING` (sinon `409`),
  persistée avec décideur, date et raison, auditée, et diffusée (`governance.approved` /
  `governance.rejected`). Un rejet de `COLLABORATION_APPROVAL` entraîne le rejet de la
  collaboration encore `PENDING`.
- **Actions mission** :
  - `block` → `blocked` (autorisé depuis `planned` par dérogation explicite) ;
  - `unblock` → `queued` (retour à la préparation, jamais à l'exécution) ;
  - `cancel` → `cancelled` (diffuse `mission.cancelled`, propage aux tâches et workflows).
- Chaque action crée une `GovernanceRequest` `APPROVED` traçable, un `MissionLog`, un audit et
  un événement `agent_activity_events`.
- **Synchronisation** : après blocage/déblocage/annulation, l'orchestration et le workflow
  concernés sont recalculés de façon déterministe ; la tâche et l'étape reflètent le nouvel état
  (`BLOCKED`, `READY`, `CANCELLED`).

## 8. Supervision

Service : `SupervisionService` (`supervision_service.py`).

- `GET /supervision/overview` agrège exclusivement des faits PostgreSQL pour l'organisation
  par défaut `nexora` : missions par statut, compteurs de préparation, orchestrations,
  workflows, attributions actives, leads actifs, spécialistes désactivés, collaborations et
  demandes de gouvernance en attente, 20 derniers événements (CEO uniquement).
- `GET /supervision/agents` retourne les **5 leads actifs** avec disponibilité déclarée,
  responsabilités, nombre de missions/attributions, demandes entrantes, messages non lus et
  activité récente, ainsi que le compteur des **18 spécialistes désactivés** (0 activé).
- Aucune donnée n'est simulée : les compteurs proviennent des tables réelles.

## 9. Événements temps réel

Les événements sont persistés (`events`) puis publiés via Redis Pub/Sub (`nexora:events`) vers
`GET /api/v1/events/stream` (SSE), avec reprise `Last-Event-ID`.

Types Phase 5 ajoutés à `NexoraEventType` :

- Orchestration / tâches : `orchestration.created`, `orchestration.updated`, `task.assigned`,
  `task.reassigned`, `task.ready`, `task.blocked` ;
- Collaboration / messages : `collaboration.requested`, `collaboration.accepted`,
  `collaboration.rejected`, `agent.message.created` ;
- Workflows : `workflow.created`, `workflow.blocked`, `workflow.transitioned` ;
- Gouvernance / mission : `governance.approval_required`, `governance.approved`,
  `governance.rejected`, `mission.cancelled`.

Le frontend consomme ces événements via `useNexoraEvents` pour rafraîchir les quatre vues
Phase 5 (`/supervision`, `/collaboration`, `/workflows`, `/governance`).

## 10. Frontière Phase 5 → Phase 6

| Aspect | Phase 5 (implémenté) | Phase 6 (hors périmètre) |
|---|---|---|
| Agents | 5 leads Phase 1 utilisables comme responsables/attributaires | Activation et exécution des agents/spécialistes |
| Missions | Préparation, DAG, attribution, états préparatoires | Exécution réelle, reprise, livrables produits |
| Workflows | Définition/instance/étapes/transitions de préparation | Moteur d'exécution asynchrone, workers |
| Skills | Vérification `APPROVED` non modifié avant attribution | Exécution de skills |
| Runtime | Aucun lancement, aucun `agy -p`, aucun sous-processus | Runtime Antigravity contrôlé et audité |
| Drapeaux | `ANTIGRAVITY_RUNTIME_ENABLED=false`, `ANTIGRAVITY_PLANNING_ENABLED=false` | Activation explicite ultérieure, hors Phase 5 |
| Décision | CEO souverain, backend-side, auditée | Gouvernance d'exécution étendue |

Aucun endpoint Phase 5 ne déclenche d'exécution ; une tentative sur un chemin inexistant
(`/execute`) renvoie `404`/`405`, et toute transition ciblant un état d'exécution renvoie `409`.
