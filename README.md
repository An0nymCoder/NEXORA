# NEXORA

Entreprise virtuelle pilotée par des agents IA spécialisés sous la direction stratégique du **Founder & CEO**.

> **Statut actuel :** Phase 0 — Initialisation technique terminée. Aucun service n'est lancé et le développement applicatif démarre en Phase 1.

## Architecture retenue (Phase 0 / Phase 1)

- **Style architectural** : Monolithe modulaire avec workers isolés (sans Temporal au démarrage).
- **Frontend** : Next.js, React, TypeScript (`apps/web`, port `3200`). Référence visuelle initiale : [NEXORA — Bureau des agents.html](Doc/NEXORA%20%E2%80%94%20Bureau%20des%20agents.html).
- **Backend** : Python, FastAPI (`apps/api`, port `8100`), API REST `/api/v1` et flux temps réel **SSE**.
- **Données** : PostgreSQL + `pgvector` (port `5442`, source de vérité unique), Redis (port `6380`).
- **Stockage** : Interface compatible S3 avec MinIO optionnel en développement (`--profile storage`, ports `9010`/`9011`).
- **AI Gateway** : Couche multi-fournisseurs avec **Ollama** comme premier adaptateur de test (`http://localhost:11434`).

## Organisation des agents

- **Phase 1 (5 agents de pilotage configurés)** :
  - **Awa** — Secrétaire Générale (Chief of Staff IA)
  - **Moussa** — CTO / Development Lead (`Development`)
  - **Fatou** — Head of Audiovisual Production (`Audiovisual`)
  - **Aminata** — Head of Social Media (`Social Media`)
  - **Cheikh** — Head of Business Development (`Opportunities`)
- **Phase 2 (18 spécialistes prévus)** : documentés dans `agents/roster.json` (`enabled: false`), non exécutables à ce stade.

## Structure du monorepo

```text
NEXORA/
├── apps/               # Applications web (Next.js) et api (FastAPI)
├── core/               # Domaines du monolithe modulaire (engine, gateway, skills, etc.)
├── agents/             # Référentiel et fiches des agents (Phase 1 active, Phase 2 cataloguée)
├── workers/            # Workers asynchrones et Local Runtime Ubuntu (Phase 6)
├── infrastructure/     # Configuration PostgreSQL, Redis, S3/MinIO et Docker
├── skills/             # Registre, politiques et schémas du Skill Manager
├── docs/               # Documentation technique complémentaire et conventions
├── tests/              # Stratégie et suites de tests
├── scripts/            # Outils de vérification (lecture seule / dev)
├── Doc/                # Documents métier et maquette HTML de référence (non modifiés)
├── DocTechnique/       # Spécifications techniques initiales (non modifiées)
└── Logo/               # Visuels de marque candidats (non modifiés)
```

## Documentation clé

- [Architecture du monorepo](docs/architecture/MONOREPO_ARCHITECTURE.md)
- [Plan des ports et ressources](docs/architecture/PORTS_AND_RESOURCES.md)
- [Conventions de développement](docs/specifications/CONVENTIONS_DEVELOPPEMENT.md)
- [Variables d'environnement](docs/specifications/VARIABLES_ENVIRONNEMENT.md)
- [Spécification du Skill Manager](docs/specifications/SKILL_MANAGER_SPEC.md)
- [Sécurité et gouvernance](docs/governance/SECURITE_ET_GOUVERNANCE.md)
- [Conventions API et SSE](docs/api/API_CONVENTIONS.md)
- [Feuille de route de référence](DocTechnique/14_ROADMAP.md)
