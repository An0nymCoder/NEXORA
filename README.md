# NEXORA

Entreprise virtuelle pilotée par des agents IA spécialisés sous la direction stratégique du **Founder & CEO**.

> **Statut actuel :** Phase 2 — Organisation, gouvernance de base (RBAC + audit) et temps réel SSE opérationnels.

## Architecture en place (Phases 1 & 2)

- **Style architectural** : Monolithe modulaire (`apps/api`) sans Temporal ni microservices.
- **Frontend** : Next.js, React, TypeScript, Tailwind CSS, Framer Motion (`apps/web`, `127.0.0.1:3200`).
- **Backend** : Python 3.12, FastAPI, SQLAlchemy 2 async, Alembic, Argon2, JWT + révocation Redis, RBAC & SSE (`apps/api`, `127.0.0.1:8100`).
- **Données & Temps réel** : PostgreSQL + `pgvector` (`127.0.0.1:5442`, source de vérité unique incluant `events` et `audit_logs`), Redis (`127.0.0.1:6380`, révocation JWT + Pub/Sub SSE).
- **Stockage** : Interface compatible S3 avec MinIO optionnel (`--profile storage`, `127.0.0.1:9010`/`9011`).

## Lancer et arrêter NEXORA en local

```bash
# 1. Vérifier les ports dédiés
./scripts/check_ports.sh

# 2. Démarrer l'infrastructure de base (PostgreSQL + Redis)
docker compose up -d postgres redis

# 3. Appliquer les migrations et lancer l'API FastAPI
cd apps/api
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100

# 4. Dans un second terminal, lancer le frontend Next.js
cd apps/web
npm run start   # ou `npm run dev` en développement

# 5. Arrêter les conteneurs NEXORA uniquement (sans toucher aux autres projets)
docker compose down
```

## Documentation clé

- [Backend FastAPI (`apps/api`)](apps/api/README.md)
- [Frontend Next.js (`apps/web`)](apps/web/README.md)
- [Architecture du monorepo](docs/architecture/MONOREPO_ARCHITECTURE.md)
- [Plan des ports et ressources](docs/architecture/PORTS_AND_RESOURCES.md)
- [Conventions de développement](docs/specifications/CONVENTIONS_DEVELOPPEMENT.md)
- [Variables d'environnement](docs/specifications/VARIABLES_ENVIRONNEMENT.md)
- [Sécurité et gouvernance](docs/governance/SECURITE_ET_GOUVERNANCE.md)
- [Conventions API et SSE](docs/api/API_CONVENTIONS.md)
- [Feuille de route de référence](DocTechnique/14_ROADMAP.md)
