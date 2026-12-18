# 08 — Données et base de données

## 1. Entités principales
- `users` : comptes humains.
- `roles`, `permissions`, `user_roles` : contrôle d'accès.
- `organization` : entreprise.
- `departments` : départements.
- `agents` : profils IA.
- `agent_versions` : instructions et configuration versionnées.
- `projects` : projets.
- `workflows` : processus.
- `tasks` : missions et sous-tâches.
- `task_dependencies` : dépendances.
- `task_assignments` : affectations.
- `task_runs` : tentatives d'exécution.
- `deliverables` : livrables.
- `files` : métadonnées des fichiers.
- `skills`, `skill_versions`, `agent_skills` : catalogue et habilitations.
- `tool_definitions`, `tool_permissions` : outils et politiques.
- `approvals` : demandes de validation.
- `events` : événements métier.
- `audit_logs` : traces de sécurité.
- `model_providers`, `model_configs`, `model_usage` : configuration et coûts.
- `memory_items` : éléments de mémoire.

## 2. Relations conceptuelles
- Un département contient plusieurs agents.
- Un projet contient plusieurs workflows et tâches.
- Une tâche peut avoir un parent et plusieurs dépendances.
- Une tâche est assignée à un agent ou à un utilisateur.
- Une tâche peut produire plusieurs livrables.
- Une approbation concerne une action ou une version de plan.
- Un skill possède plusieurs versions et peut être habilité pour plusieurs agents.

## 3. Conventions
- Identifiants UUID.
- Dates en UTC, affichage dans le fuseau utilisateur.
- `created_at`, `updated_at` sur les entités modifiables.
- Soft delete seulement lorsque justifié ; audit séparé pour les suppressions.
- Transactions pour les changements de statut critiques.
- Index sur statuts, propriétaires, dates et clés étrangères.
- Migration de schéma versionnée.

## 4. Fichiers
Les binaires sont stockés dans un stockage objet. PostgreSQL conserve propriétaire, taille, type MIME, checksum, chemin objet, mission liée et classification. Les accès passent par des URL signées à durée limitée.

## 5. Événements
Un événement métier possède `id`, `type`, `aggregate_type`, `aggregate_id`, `payload`, `created_at`, `actor_id`, `correlation_id`. Les événements destinés au client ne doivent pas exposer les données internes ou secrets.

## 6. Évolution
Le schéma détaillé SQL sera créé pendant le premier sprint après validation des flux MVP. Éviter de figer trop tôt des champs qui ne correspondent pas aux écrans et actions réels.
