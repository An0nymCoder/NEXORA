# NEXORA — Phase 8 : Préparation à la Production (DevOps)

**Date :** 2026-12-22  
**Statut :** Dossier de préparation validé pour revue CEO — **aucun déploiement en production effectué**.

---

## 1. Architecture cible & Dépendances

- **API Backend (`apps/api`)** : Python 3.12, Uvicorn/Gunicorn (`127.0.0.1:8100`), workers asynchrones SQLAlchemy.
- **Worker Outbox (`workers/outbox_worker.py`)** : processus autonome dédié publiant `event_outbox` vers Redis Pub/Sub.
- **Frontend (`apps/web`)** : Next.js 15 (`npm run build` + `npm run start`, `127.0.0.1:3200`).
- **Base de données** : PostgreSQL 16 + `pgvector` (`docker-compose.yml`, limite 512M / 1.0 CPU en dev).
- **Cache / PubSub** : Redis 7 Alpine (`--maxmemory 192mb --maxmemory-policy allkeys-lru`).

---

## 2. Variables d'environnement & Secrets

- Référence complète : `docs/specifications/VARIABLES_ENVIRONNEMENT.md` et `.env.example`.
- Secrets obligatoires à générer par environnement (jamais versionnés) : `JWT_SECRET_KEY` (>= 32 chars), `CEO_INITIAL_PASSWORD`, `POSTGRES_PASSWORD`, `REDIS_URL`, `GEMINI_API_KEY` (uniquement lors de l'activation autorisée).
- Verrous de sécurité à maintenir jusqu'à autorisation explicite :
  - `ANTIGRAVITY_PLANNING_ENABLED=false`
  - `ANTIGRAVITY_RUNTIME_ENABLED=false`
  - `SKILLS_ALLOW_SCRIPT_EXECUTION=False`

---

## 3. Procédures opérationnelles (Démarrage, Sauvegarde, Migration, Rollback)

### Démarrage contrôlé
```bash
./scripts/check_ports.sh
docker compose up -d postgres redis
cd apps/api && .venv/bin/alembic upgrade head
cd apps/api && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8100
python3 workers/outbox_worker.py
cd apps/web && npm run build && npm run start
```

### Health checks & Monitoring
- API : `GET /api/v1/health` (vérifie PostgreSQL et Redis).
- Outbox : `GET /api/v1/events/outbox/metrics` (`pending_count`, `failed_count`, `oldest_pending_age_seconds`).
- Logs : JSON structuré UTC avec `correlation_id` et masquage des secrets.

### Sauvegarde & Restauration PostgreSQL
```bash
# Sauvegarde logique avant migration
pg_dump -Fc -U "$POSTGRES_USER" -h 127.0.0.1 -p 5442 "$POSTGRES_DB" > backup_$(date +%Y%m%d_%H%M%S).dump

# Restauration
pg_restore -c -U "$POSTGRES_USER" -h 127.0.0.1 -p 5442 -d "$POSTGRES_DB" backup_YYYYMMDD_HHMMSS.dump
```

### Stratégie de Migration & Rollback
- Avant d'appliquer `alembic upgrade head` sur `nexora_dev` (actuellement en `20261219_0009`), effectuer un `pg_dump` complet.
- Rollback schéma : `.venv/bin/alembic downgrade <revision_cible>` (chaîne linéaire `0001` → `0012` testée).
- Rollback applicatif : redémarrer sur le tag/commit précédent après `alembic downgrade` si nécessaire.

---

## 4. Conditions préalables obligatoires avant production réelle

1. Autorisation explicite du CEO pour migrer `nexora_dev` de `20261219_0009` vers `20261220_0012`.
2. Mise en place d'une isolation conteneurisée (cgroups v2, seccomp, egress réseau restreint) avant toute activation de `ANTIGRAVITY_RUNTIME_ENABLED=true`.
3. Configuration des sauvegardes automatisées PostgreSQL et supervision du processus `workers/outbox_worker.py` (systemd/supervisor).
4. Validation E2E Playwright contre un backend FastAPI + PostgreSQL réel de staging (en complément du mock API).
