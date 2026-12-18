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

- Niveaux 0 à 4 : les actions externes, dépenses, publications publiques, engagements contractuels et déploiements en production restent strictement soumis à validation humaine CEO (moteur complet d'approbations prévu en Phase 5).
