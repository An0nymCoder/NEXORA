# NEXORA

Entreprise virtuelle pilotée par des agents IA spécialisés sous la direction stratégique du **Founder & CEO**.

> **Statut actuel :** Phase 5 — Collaboration, orchestration déterministe, délégation contrôlée, communication inter-agents, workflows de préparation et gouvernance CEO opérationnels (sans aucune exécution réelle d'agent, de skill ou de mission).

## Architecture en place (Phases 1 à 5)

- **Style architectural** : Monolithe modulaire (`apps/api`), PostgreSQL source de vérité, Redis Pub/Sub pour les événements/SSE, sans Temporal ni microservices.
- **Frontend** : Next.js, React, TypeScript, Tailwind CSS, Framer Motion (`apps/web`, `127.0.0.1:3200`), pages Phase 5 `/supervision`, `/collaboration`, `/workflows`, `/governance`.
- **Backend** : Python 3.12, FastAPI, SQLAlchemy 2 async, Alembic, Argon2, JWT + révocation Redis, RBAC, SSE, orchestration DAG déterministe, gouvernance CEO, supervision temps réel (`apps/api`, `127.0.0.1:8100`).
- **Données & Temps réel** : PostgreSQL + `pgvector` (`127.0.0.1:5442`), Redis (`127.0.0.1:6380`).
- **Frontière Phase 5** : `READY` = préparé pour une future exécution Phase 6 ; aucun lancement d'agent/skill, `IN_PROGRESS`/`COMPLETED`/`FAILED` refusés (`409`), `ANTIGRAVITY_RUNTIME_ENABLED=false`, `ANTIGRAVITY_PLANNING_ENABLED=false`, 18 spécialistes désactivés.
- **Prochaine étape (Phase 6)** : exécution réelle contrôlée des missions préparées (hors périmètre actuel).

## Lancer et arrêter NEXORA en local

```bash
./scripts/check_ports.sh
docker compose up -d postgres redis

# Terminal 1 — API FastAPI
cd apps/api && .venv/bin/alembic upgrade head && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100

# Terminal 2 — Frontend Next.js
cd apps/web && npm run start

# Arrêt des conteneurs NEXORA uniquement
docker compose down
```

## Documentation clé

- [Backend FastAPI (`apps/api`)](apps/api/README.md)
- [Frontend Next.js (`apps/web`)](apps/web/README.md)
- [Architecture du monorepo](docs/architecture/MONOREPO_ARCHITECTURE.md)
- [Sécurité et gouvernance](docs/governance/SECURITE_ET_GOUVERNANCE.md)
- [Conventions API et SSE](docs/api/API_CONVENTIONS.md)
- [Phase 5 — Architecture collaboration, orchestration & gouvernance](docs/architecture/PHASE5_ORCHESTRATION_COLLABORATION.md)
- [Phase 5 — API, modèle de données, permissions & configuration](docs/specifications/PHASE5_API_MODEL_PERMISSIONS.md)
- [Feuille de route de référence](DocTechnique/14_ROADMAP.md)
