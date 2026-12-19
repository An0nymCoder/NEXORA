# Sécurité et Gouvernance NEXORA

Ce document synthétise les garde-fous issus de `DocTechnique/05_GOUVERNANCE_ET_SECURITE.md` appliqués en Phase 1 et Phase 2.

## 1. Contrôle d'accès RBAC (Phase 2)

- Tables PostgreSQL : `roles`, `permissions`, `role_permissions`, `user_roles`.
- Rôles système :
  - `ceo` : toutes les permissions d'administration organisationnelle (`org:read`, `org:write`, `department:read`, `department:write`, `department:delete`, `agent:read`, `agent:write`, `audit:read`, `events:read`, `events:stream`).
  - `member` : consultation uniquement (`org:read`, `department:read`, `agent:read`, `events:read`, `events:stream`).
  - `ai_agent` : **aucune permission d'administration** (`403 Forbidden` sur les routes d'administration).
- Chaque refus d'autorisation est enregistré dans `audit_logs` (`auth.permission.denied`, `status="denied"`).

## 2. Verrous de gouvernance Phase 2

- **Aucun contournement possible côté API** : `PATCH /api/v1/agents/{id}` refuse (`403`) toute modification de `is_enabled`, `is_executable`, `status`, `exclusions` ou `governance_rules` et trace `agent.governance_violation.denied`.
- Les 5 responsables conservent leur statut `configured` (`is_executable = false`).
- Les 18 spécialistes conservent `is_enabled = false`, `is_executable = false`, `status = "disabled"`.
- La suppression de la direction transversale `management` est interdite (`403`) et la suppression d'un département contenant des agents est bloquée (`409 Conflict`).

## 3. Niveaux d'autonomie (Phases ultérieures)

- Niveaux 0 à 4 : les actions externes, dépenses, publications publiques, engagements contractuels et déploiements en production restent strictement soumis à validation humaine CEO.

## 4. Gouvernance et collaboration Phase 5

- **Frontière de phase** : aucun lancement d'agent, de skill, de mission ou de runtime en Phase 5. `READY` signifie « préparé pour une future exécution Phase 6 » ; les états `IN_PROGRESS`, `COMPLETED`, `FAILED` sont refusés côté backend (`409`) pour toute transition de workflow. Aucun endpoint `/execute` n'existe.
- **Drapeaux inchangés** : `ANTIGRAVITY_RUNTIME_ENABLED=false` et `ANTIGRAVITY_PLANNING_ENABLED=false` restent strictement à `false`.
- **Agents** : seuls les 5 leads Phase 1 (`awa`, `moussa`, `fatou`, `aminata`, `cheikh`) sont utilisables comme responsables/attributaires. Les 18 spécialistes Phase 2 restent désactivés et non exécutables ; toute attribution ou messagerie vers eux est refusée (`403`).
- **Décision CEO** : seul le rôle `ceo`/superuser peut approuver ou rejeter une demande de gouvernance, répondre à une collaboration, ou bloquer/débloquer/annuler une mission. Les identités agent IA (`ai_agent`, `agent`, `service_agent`) ne détiennent aucune permission et sont explicitement refusées (`403`).
- **Anti-auto-approbation** : un agent ou un membre ne peut ni s'attribuer de permission/rôle via un message structuré (liste noire de clés, `400`), ni usurper un agent expéditeur (`403`), ni contourner l'approbation CEO requise pour une collaboration inter-département (`409`).
- **Délégation** : les changements inter-département exigent `ceo_approved=true` **et** un acteur CEO (`403` sinon). Les skills doivent être `APPROVED` et non modifiés (`409`).
- **Isolation organisationnelle** : les ressources d'une autre organisation renvoient `403` ; les listes sont filtrées.
- **Traçabilité** : chaque décision/refus sensible est journalisé dans `audit_logs`, `events` et `agent_activity_events` (append-only).
- **Voir aussi** : `docs/architecture/PHASE5_ORCHESTRATION_COLLABORATION.md` et `docs/specifications/PHASE5_API_MODEL_PERMISSIONS.md`.
