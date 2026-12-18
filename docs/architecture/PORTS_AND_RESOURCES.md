# Plan des Ports et Allocation des Ressources

## 1. Contexte de la machine hôte

Lors de l'audit initial, plusieurs services tiers sont actifs sur l'hôte Ubuntu (`15 GiB RAM`, ~`4,3 GiB` disponibles, pas de GPU NVIDIA). Les ports suivants sont occupés ou réservés par d'autres projets et **ne doivent jamais être utilisés par NEXORA** :

`3001`, `3306`, `3307`, `3308`, `3309`, `5432`, `5433`, `5439`, `6379`, `8080`, `8765`, `11434` (Ollama local existant).

## 2. Plan des ports dédiés NEXORA

| Service | Rôle | Port hôte NEXORA | Port interne conteneur | Binding local | Statut d'activation |
|---|---|---:|---:|---|---|
| `web` (Next.js) | Interface CEO | `3200` | `3200` | `127.0.0.1` | Phase 1 |
| `api` (FastAPI) | API REST `/api/v1` + SSE | `8100` | `8100` | `127.0.0.1` | Phase 1 |
| `postgres` (`pgvector/pgvector:pg16`) | Base principale + vecteurs | `5442` | `5432` | `127.0.0.1` | Phase 1 |
| `redis` (`redis:7-alpine`) | Cache & file légère | `6380` | `6379` | `127.0.0.1` | Phase 1 |
| `minio` (S3 API) | Stockage objet compatible S3 | `9010` | `9000` | `127.0.0.1` | Optionnel (`--profile storage`) |
| `minio` (Console) | Administration MinIO | `9011` | `9001` | `127.0.0.1` | Optionnel (`--profile storage`) |
| `ollama` (existant sur l'hôte) | Premier adaptateur IA de test | `11434` | N/A | `127.0.0.1` | Externe réutilisé (non géré par NEXORA) |

## 3. Enveloppe mémoire des conteneurs (dev léger)

- `nexora-postgres` : limite `512 MiB` / `1.0` CPU.
- `nexora-redis` : limite `256 MiB` (`maxmemory 192mb`) / `0.5` CPU.
- `nexora-minio` (optionnel) : limite `384 MiB` / `0.5` CPU.
- **Total infra Docker de base (Postgres + Redis)** : **768 MiB max**, compatible avec la RAM disponible sur la machine.

## 4. Règles strictes

- Ne jamais exposer les ports de base de données, Redis ou MinIO sur `0.0.0.0` en local : binder sur `127.0.0.1`.
- Avant tout démarrage en Phase 1, exécuter `scripts/check_ports.sh` pour vérifier qu'aucun port NEXORA n'a été pris entre-temps.
- Ne jamais stopper, redémarrer ou modifier les conteneurs appartenant à d'autres projets.
