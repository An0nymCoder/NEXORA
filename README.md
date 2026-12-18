# NEXORA

Entreprise virtuelle pilotée par des agents IA spécialisés sous la direction stratégique du **Founder & CEO**.

> **Statut actuel :** Phase 3 — Awa (coordination contrôlée), conversations persistées, moteur de missions (machine à états, délégation hiérarchique, DAG de dépendances) et suivi temps réel SSE opérationnels.

## Architecture en place (Phases 1 à 3)

- **Style architectural** : Monolithe modulaire (`apps/api`) sans Temporal ni microservices.
- **Frontend** : Next.js, React, TypeScript, Tailwind CSS, Framer Motion (`apps/web`, `127.0.0.1:3200`).
- **Backend** : Python 3.12, FastAPI, SQLAlchemy 2 async, Alembic, Argon2, JWT + révocation Redis, RBAC, SSE, Orchestration Awa & Missions (`apps/api`, `127.0.0.1:8100`).
- **Données & Temps réel** : PostgreSQL + `pgvector` (`127.0.0.1:5442`), Redis (`127.0.0.1:6380`).
- **Prochaine étape (Phase 4)** : AI Gateway multi-fournisseurs (Ollama/cloud) et Skill Manager.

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
- [Feuille de route de référence](DocTechnique/14_ROADMAP.md)
