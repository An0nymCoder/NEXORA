# NEXORA — Phase 8 : Audit Global de l'Architecture

**Date :** 2026-12-22  
**Périmètre :** Monorepo complet (`apps/api`, `apps/web`, `agents/`, `skills/`, `workers/`, `infrastructure/`, `docs/`).

---

## 1. Architecture réelle observée

- **Style architectural** : monolithe modulaire FastAPI (`apps/api`) + frontend Next.js 15 / React 19 (`apps/web`), sans microservices ni Temporal.
- **Persistance & Événements** : PostgreSQL 16 + `pgvector` (source de vérité), Transactional Outbox (`EventOutbox` + `workers/outbox_worker.py`), Redis 7 Pub/Sub + SSE (`/api/v1/events/stream`, `Last-Event-ID`).
- **Séparation des responsabilités** :
  - `app/api/v1/endpoints/*` : contrôleurs REST minces protégés par `require_permission(...)`.
  - `app/services/*` : logique métier (Awa, missions, orchestration, délégation, communication, collaboration, gouvernance, exécution, reprise, supervision, virtual office, budget AI).
  - `app/modules/*` : briques transverses (`identity`, `runtime`, `ai_gateway`, `skills`, `events`, `orchestration`, `phase5`).
  - `app/database/models/*` : modèles SQLAlchemy 2 async (39 tables publiques en schéma `20261220_0012`).
- **Import & Dépendances circulaires** : `import app.main` vérifié sans aucune dépendance circulaire.

---

## 2. Anomalies identifiées et corrections réalisées

| Anomalie | Localisation | Impact | Correction réalisée |
|---|---|---|---|
| **Dérive modèle/migration `alembic check`** (`uq_event_outbox_event_id`) | `apps/api/app/database/models/event.py` (`EventOutbox`) | `alembic check` signalait une contrainte unique manquante côté modèle | Ajout de `UniqueConstraint("event_id", name="uq_event_outbox_event_id")` dans `__table_args__` (`alembic check` désormais 100 % vert : `No new upgrade operations detected`). |
| **Documentation racine obsolète** | `README.md` | Indiquait encore "Phase 5" et ne référençait pas Phases 6–8 | Mis à jour pour refléter l'état réel Phases 1–8 + création de l'index centralisé `docs/README.md`. |
| **Divergence `nexora_dev` vs `nexora_test`** | Bases PostgreSQL | `nexora_dev` est en `20261219_0009` (35 tables) vs `20261220_0012` (39 tables) sur `nexora_test` | Documenté sans modifier `nexora_dev` (règle de non-modification respectée). |

---

## 3. Risques restants & Dépendances

- **Conteneurisation OS** : le sandboxing runtime repose sur `RLIMIT_AS`/`RLIMIT_CPU`, sanitisation env, containment workspace et `toolPermission="strict"` ; l'isolation cgroups v2 / seccomp / réseau reste à déployer avant activation réelle.
- **Spécialistes Phase 2** : les 18 spécialistes n'ont pas encore de fichiers YAML individuels ni de skills `APPROVED` dédiés (`is_enabled=False`, `is_executable=False`).
- **E2E Playwright** : validé contre `mock-api-server.mjs` et non contre le backend FastAPI + PostgreSQL en direct.

---

## 4. État global du système

Cohérent, sans duplication de services, sans dépendance circulaire, avec zéro dérive schéma/modèles (`alembic check` vert) et tous les verrous d'exécution réelle maintenus.
