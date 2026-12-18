# 02 — Architecture générale

## 1. Vue logique

```text
Navigateur
   |
   v
NEXORA Web (Next.js)
   |
   v
API / Backend (FastAPI)
   |
   +-- Identity & Access
   +-- Organization / Agents
   +-- Projects / Tasks / Files
   +-- Governance / Approvals
   +-- Agent Engine / Orchestration
   +-- Skill Manager
   +-- AI Gateway
   +-- Event & Audit service
   |
   +--> PostgreSQL (+ pgvector si recherche vectorielle justifiée)
   +--> Redis (cache / file légère si nécessaire)
   +--> Object Storage (fichiers)
   +--> Workflow Engine (à introduire selon complexité)
   |
   +--> Cloud workers
   +--> Local Runtime sécurisé (Ubuntu)
```

## 2. Architecture recommandée
Commencer par un **monolithe modulaire** : un backend déployable unique, organisé en domaines indépendants. Les tâches longues sont exécutées par des workers séparés. Cette approche limite la complexité opérationnelle tout en permettant d'extraire des services plus tard.

## 3. Stack cible
- Frontend : Next.js, React, TypeScript.
- Interface 3D : Three.js via React Three Fiber, seulement pour le bureau virtuel.
- Animations UI : Framer Motion ou alternative maintenue.
- Backend : Python + FastAPI.
- Données relationnelles : PostgreSQL.
- Recherche sémantique : pgvector, après définition des cas d'usage.
- Cache / coordination : Redis lorsque nécessaire.
- Stockage fichiers : stockage objet compatible S3.
- Temps réel : WebSocket ou Server-Sent Events.
- Exécution : workers Python conteneurisés.
- Déploiement : Docker, puis orchestration plus avancée si la charge le justifie.

Temporal est une option solide pour les workflows durables, les reprises, temporisations et approbations. Il peut être introduit lorsque les workflows dépassent les capacités d'une file simple. Le choix définitif sera fait après un prototype technique.

## 4. Modules backend
- `identity` : comptes, sessions, rôles et permissions.
- `organization` : entreprise, départements, organigramme.
- `agents` : profils, instructions, état, disponibilité.
- `projects` : projets et objectifs.
- `tasks` : missions, dépendances, affectations et livrables.
- `orchestration` : planification, délégation et reprise.
- `governance` : règles, approbations et limites.
- `skills` : catalogue, versions et politiques d'utilisation.
- `ai_gateway` : adaptateurs fournisseurs, sélection modèle, quotas.
- `tools` : outils disponibles et permissions.
- `memory` : mémoire de mission, agent et organisation.
- `files` : métadonnées et accès aux fichiers.
- `events` : notifications et flux temps réel.
- `audit` : journal immuable des actions importantes.

## 5. Frontières de confiance
- Le navigateur n'accède jamais directement aux clés API.
- Le backend valide chaque action et chaque permission.
- Les workers reçoivent des tâches limitées et des identifiants temporaires.
- Le Local Runtime initie une connexion sortante vers le serveur.
- Les skills ne sont pas exécutés comme du code de confiance par défaut.
- Les fichiers sont contrôlés avant traitement et servis avec des URL temporaires.

## 6. Source de vérité
PostgreSQL est la source de vérité des utilisateurs, agents, missions, approbations, événements métier et métadonnées. Le stockage objet conserve les fichiers binaires. Redis ne doit pas devenir la seule copie d'une donnée métier.
