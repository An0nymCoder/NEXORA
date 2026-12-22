# NEXORA — Rapport Final de Déploiement Staging Contrôlé

**Date :** 2026-12-22  
**Branche :** `main` (`aa2e40d`, aucun commit/push/reset)  
**Cible :** Environnement Staging local isolé (`127.0.0.1:5443` / `6381` / `8101` / `3201`)

---

## 1. Audit préalable au déploiement
- `infrastructure/docker/docker-compose.staging.yml` et `.env.staging.example` audités.
- Ressources hôte vérifiées : `5.5 Gi` RAM disponible sur `15 Gi`, `52 Go` disque libre, ports `5443`, `6381`, `8101`, `3201` libres avant démarrage.
- Isolation stricte vérifiée vis-à-vis de `nexora-postgres` (`127.0.0.1:5442`, `nexora_dev`) et `nexora-redis` (`127.0.0.1:6380`).

## 2. Rapport de déploiement staging
- Création de `.env.staging` (ignoré par `.gitignore`, secrets générés aléatoirement et non exposés).
- Correction de syntaxe shell sur `.env.staging` et `.env.staging.example` (`CEO_FULL_NAME="Founder & CEO"`, `CORS_ORIGINS='[...]'`) pour compatibilité `source .env.staging`.
- Build production Next.js (`npm run build`, 48/48 pages) et démarrage des 5 services staging (`postgres`, `redis`, `uvicorn`, `outbox_worker.py`, `next start`).

## 3. État des conteneurs et services
| Service | Endpoint / Conteneur | État observé |
|---|---|---|
| PostgreSQL Staging | `nexora-staging-postgres` (`127.0.0.1:5443`) | **Up (healthy)** |
| Redis Staging | `nexora-staging-redis` (`127.0.0.1:6381`) | **Up (healthy)** |
| FastAPI API | `uvicorn app.main:app` (`127.0.0.1:8101`, `env=staging`) | **Up** (bootstrap `1` CEO, `5` depts, `23` agents) |
| Outbox Worker | `workers/outbox_worker.py` | **Up** (`28` événements publiés, `0` échec, `0` en attente) |
| Next.js Frontend + BFF | `next start` (`127.0.0.1:3201`) | **Up** (`HTTP 200` sur `/login` et `/api/health`) |

## 4. Résultats des migrations
- `nexora_staging` migrée de `<base>` → `20261220_0012 (head)` ; `alembic check` : `No new upgrade operations detected.`
- `nexora_dev` vérifiée intacte : `alembic_version = 20261219_0009`.

## 5. Résultats des healthchecks
- `GET http://127.0.0.1:8101/api/v1/health` : `{"status":"healthy","environment":"staging","dependencies":{"postgresql":{"status":"up","latency_ms":3.1},"redis":{"status":"up","latency_ms":2.38}}}`.
- `GET http://127.0.0.1:3201/api/health` (BFF) : `{"status":"healthy","environment":"staging","dependencies":{"postgresql":{"status":"up","latency_ms":1.74},"redis":{"status":"up","latency_ms":0.7}}}`.
- `GET http://127.0.0.1:8101/api/v1/events/stream` : `HTTP 200 text/event-stream`.

## 6. Résultats des tests backend et frontend
- **Ruff (`apps/api`)** : `All checks passed!`
- **Pytest (`apps/api`, sur `nexora_test`)** : **127 passed, 1 skipped** (65.19s)
- **TypeScript / ESLint / Vitest / Next Build** : 0 erreur, **14 test files / 31 tests passed**, 48/48 pages buildées.
- **Vérification HTTP/BFF/Outbox/SSE directe sur staging live** : `BFF_ROUTES_OK: 4/4`, `OUTBOX_WORKER_OK: published=28 pending=0 failed=0`, `SSE_STREAM_OK`.

## 7. Résultats des tests fonctionnels d'Awa en simulation (sur staging live)
- Création et lecture de conversation (`/api/v1/awa/conversations`) : **Passé**.
- Demande ambiguë (`missing_information` détectée) + rejet CEO (`/reject`) : **Passé**.
- Demande complexe multi-départements (≥3 responsables, DAG) + approbation CEO (`/approve` → `APPROVED`) : **Passé**.
- `auto_execution_enabled=False` confirmé sur tous les brouillons.

## 8. Vérification des verrous de sécurité et d'exécution
- `planning_llm_enabled=False`, `mission_runtime_enabled=False`, `runtime_enabled=False`.
- `provider=antigravity`, `model=gemini-4-hydrogen-low`, `effort=low`, `client_override_allowed=False`.
- `SKILLS_ALLOW_SCRIPT_EXECUTION=False`.
- 5 responsables `is_enabled=True, is_executable=False` ; 18 spécialistes `is_enabled=False, is_executable=False`.

## 9. Anomalies et corrections effectuées
- **Anomalie corrigée** : `.env.staging` et `.env.staging.example` contenaient `CEO_FULL_NAME=Founder & CEO` et `CORS_ORIGINS=[...]` sans guillemets shell, provoquant une erreur lors de `source .env.staging`. Corrigé par ajout des guillemets dans les deux fichiers.

## 10. Procédure de sauvegarde, restauration et rollback vérifiée
- `pg_dump -Fc` sur `nexora_staging` → archive `378K` générée.
- `pg_restore` sur base temporaire `nexora_staging_restore_check` → **23 agents** restaurés et vérifiés, puis base temporaire supprimée.

## 11. Disponibilité du staging & Verdict final

**STAGING VALIDÉ AVEC RÉSERVES**

*(Réserves : déploiement staging local sur l'hôte de développement sans exposition WAN ni conteneurisation daemon cgroups/seccomp pour `agy -p` ; les verrous d'exécution restent actifs.)*

**Décision sur le premier appel réel Gemini :**  
**OUI** — l'environnement staging est suffisamment stable, isolé, migré, sauvegardé et vérifié pour que le CEO examine et accorde (ou refuse) une **autorisation distincte et explicite** pour un premier appel réel contrôlé de Gemini (`ANTIGRAVITY_PLANNING_ENABLED=true` avec budget mensuel strict configuré). **Aucun appel Gemini réel n'a été effectué.**
