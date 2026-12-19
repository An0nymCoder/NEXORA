# Architecture du Monorepo NEXORA

## 1. Principe directeur

NEXORA démarre sous la forme d'un **monolithe modulaire** déployable simplement, complété par des **workers isolés** pour les traitements asynchrones ou locaux. Temporal n'est pas intégré au démarrage : l'orchestration des missions et reprises s'appuie sur PostgreSQL (états persistés) et Redis (files légères et coordination).

## 2. Cartographie des répertoires

| Dossier | Rôle | Stack / Contenu | Phase d'activation |
|---|---|---|---|
| `apps/web/` | Interface CEO, dashboards, bureau virtuel | Next.js, React, TypeScript | Phase 1 (2D/listes) -> Phase 7 (3D) |
| `apps/api/` | Point d'entrée HTTP `/api/v1` et flux SSE | Python, FastAPI | Phase 1 |
| `core/` | Modules métier du monolithe (8 domaines) | Python modulaire | Phases 1 à 5 |
| `agents/` | Définitions et fiches de rôle des agents | YAML / JSON versionnés | Phase 1 (5 leads actifs) ; Phase 2 (18 spécialistes désactivés, jamais activés en Phase 5) |
| `workers/` | Exécution asynchrone et Local Runtime Ubuntu | Python workers isolés | Phase 6 |
| `infrastructure/` | DB, Redis, stockage S3/MinIO, Docker | SQL, compose, config | Phase 1 |
| `skills/` | Catalogue, allowlist et politiques du Skill Manager | JSON / politiques | Phase 4 |
| `docs/` | Documentation technique et conventions | Markdown | Phase 0 (continue) |
| `tests/` | Tests unitaires, intégration, contrats, E2E, sécurité | Pytest / Playwright | Phase 1+ |
| `scripts/` | Utilitaires de vérification et d'exploitation | Bash / Python | Phase 0+ |

## 3. Frontières entre couches

1. **Frontend (`apps/web`)** : consomme uniquement `/api/v1` et SSE. Ne détient aucune clé API LLM ou S3.
2. **API (`apps/api`)** : valide les entrées, authentifie le CEO/collaborateurs, applique les politiques de gouvernance et délègue aux modules `core/`.
3. **Core (`core/*`)** : logique métier pure et orchestration. Seul `core/ai-gateway` parle aux fournisseurs IA ; seul `core/tool-engine` exécute des outils autorisés.
4. **Workers (`workers/*`)** : exécutent les tâches longues ou locales dans des périmètres restreints sans accès direct aux secrets globaux.

## 4. Règle sur les documents d'origine

Les dossiers `Doc/`, `DocTechnique/` et `Logo/` constituent le patrimoine de cadrage initial et **ne doivent pas être modifiés**. Toute précision technique ou évolution est consignée dans `docs/`.
