# NEXORA

Entreprise virtuelle pilotée par des agents IA spécialisés sous la direction stratégique du **Founder & CEO**.

> **Statut actuel :** Phase 8 — Validation globale & préparation à la mise en production (Phases 1 à 8 techniquement validées en environnement contrôlé ; **exécution réelle verrouillée** : `ANTIGRAVITY_RUNTIME_ENABLED=false`, `ANTIGRAVITY_PLANNING_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `auto_execution_enabled=False`, 5 responsables `is_executable=False`, 18 spécialistes désactivés).

## Architecture en place (Phases 1 à 8)

- **Style architectural** : Monolithe modulaire (`apps/api`), PostgreSQL source de vérité, Transactional Outbox (`EventOutbox` + `workers/outbox_worker.py`), Redis Pub/Sub pour les événements/SSE, sans Temporal ni microservices.
- **Frontend** : Next.js 15, React 19, TypeScript, Tailwind CSS, Three.js (`apps/web`, `127.0.0.1:3200`), incluant `/dashboard`, `/awa`, `/missions`, `/supervision`, `/collaboration`, `/workflows`, `/governance`, `/skills` et `/virtual-hq`.
- **Backend** : Python 3.12, FastAPI, SQLAlchemy 2 async, Alembic (`20261220_0012 (head)`), Argon2, JWT + révocation Redis, RBAC, SSE, orchestration DAG déterministe, RuntimeManager & ProcessSupervisor, AI Gateway (`antigravity` / `gemini-4-hydrogen-low` / `effort=low`), `ExecutionEngineService`, `SkillExecutionEngine`, `RecoveryService`, `VirtualOfficeService`.
- **Données & Temps réel** : PostgreSQL + `pgvector` (`127.0.0.1:5442`), Redis (`127.0.0.1:6380`).
- **Prochaine étape** : Décision explicite du CEO pour la migration `nexora_dev` (`20261220_0012`), le durcissement conteneur (cgroups/seccomp) et l'activation progressive.

## Lancer et arrêter NEXORA en local

```bash
./scripts/check_ports.sh
docker compose up -d postgres redis

# Terminal 1 — API FastAPI (sur environnement autorisé)
cd apps/api && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100

# Terminal 2 — Frontend Next.js
cd apps/web && npm run start

# Arrêt des conteneurs NEXORA uniquement
docker compose down
```

## Documentation clé

Consulter l'index centralisé : [docs/README.md](docs/README.md).
