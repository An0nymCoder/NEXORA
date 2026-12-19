# Architecture du Moteur de Planification d'Awa — Phase 4.3

## 1. Vue d'ensemble et responsabilité

La **Phase 4.3** dote Awa (Secrétaire Générale IA) d'un moteur structuré d'analyse et de planification connecté au **Skill Manager** (Phase 4.2), persisté en base PostgreSQL et strictement encadré par la validation humaine du CEO.

```text
Demande CEO (langage naturel)
  -> POST /api/v1/awa/analyze
  -> AwaPlanningService
       ├─ Récupère uniquement les skills APPROVED & intègres (SHA-256 vérifié)
       ├─ Exécute PlannerPort (AwaIntelligentPlanner ou AntigravityAwaPlanner)
       ├─ Persiste AwaPlanDraft (awa_plan_drafts) avec auto_execution_enabled = false
       └─ Émet audit_logs + SSE (awa.plan_created)
  -> Présentation au CEO (/awa/plans)
       ├─ Approuver (CEO uniquement) -> POST /api/v1/awa/drafts/{id}/approve
       │     ├─ Crée les missions/sous-tâches + dépendances DAG en PostgreSQL (planned / awaiting_approval)
       │     ├─ Projette les skills APPROVED en lecture seule (0444) dans le workspace isolé
       │     └─ Zéro exécution automatique (aucun appel agy -p, aucun spécialiste activé)
       └─ Refuser (CEO uniquement) -> POST /api/v1/awa/drafts/{id}/reject
             └─ Brouillon REJECTED, zéro mission créée
```

## 2. Contrats et séparation des couches

- [`PlannerPort`](../../apps/api/app/modules/orchestration/planner.py) reste le contrat unique d'analyse (`analyze_request`), recevant optionnellement les candidats `ApprovedSkillCandidate`.
- [`AwaIntelligentPlanner`](../../apps/api/app/modules/orchestration/awa_planner.py) implémente :
  - l'évaluation de complétude / ambiguïté (`valid`, `ambiguous`, `incomplete`) avec questions de clarification ;
  - l'extraction des objectifs, contraintes, livrables et compétences requises ;
  - la décomposition en missions (rattachées aux seuls 5 responsables de Phase 1 : `awa`, `moussa`, `fatou`, `aminata`, `cheikh`), sous-tâches et dépendances DAG validées sans cycle ;
  - l'estimation de complexité (`low`, `medium`, `high`, `critical`) et d'effort ;
  - la sélection exclusive de skills `APPROVED` (`select_approved_skills_for_domain`) et le signalement transparent des manques (`skill_gaps`).
- [`AntigravityAwaPlanner`](../../apps/api/app/modules/orchestration/awa_planner.py) prépare le futur branchement sur `AgentRuntimePort` avec workspace isolé, `--sandbox`, `tool_permission="strict"`, `--no-server`, `--disable-slash-commands`, schéma JSON strict et filtrage backend des slugs non `APPROVED`. En Phase 4.3, aucun appel réel `agy -p` n'est déclenché.

## 3. Persistance, RBAC et sécurité

- **Table `awa_plan_drafts`** (migration `20261219_0006`) : conserve chaque brouillon, son statut (`NEEDS_CLARIFICATION`, `PENDING_CEO_APPROVAL`, `APPROVED`, `REJECTED`), l'analyse complète (`analysis_payload`) et la liste `created_mission_ids`.
- **RBAC** :
  - `awa:read` (`ceo`, `member`)
  - `awa:analyze` (`ceo`)
  - `awa:approve` (`ceo` exclusivement ; vérifié par dépendance RBAC et contrôle explicite du rôle dans `AwaPlanningService`)
  - Le rôle `ai_agent` ne détient aucune permission.
- **Invariants de sécurité Phase 4.3** :
  - `auto_execution_enabled=false` et `auto_execution_triggered=false` imposés côté backend.
  - Aucun des 18 spécialistes Phase 2 n'est activé ni assigné.
  - Aucun skill non `APPROVED` ou dont l'empreinte SHA-256 a divergé ne peut être sélectionné ou projeté.
