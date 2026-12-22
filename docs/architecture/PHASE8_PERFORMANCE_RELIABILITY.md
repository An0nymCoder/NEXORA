# NEXORA — Phase 8 : Audit de Performance et Fiabilité

**Date :** 2026-12-22  
**Méthodologie :** Mesures réelles exécutées via `test_phase8_global_audit_and_perf.py` (`AsyncClient` + `ASGITransport` contre PostgreSQL `nexora_test` + Redis DB 15, sans inventer de métriques).

---

## 1. Mesures observées (environnement test local)

| Opération mesurée | Échantillon | Latence moyenne | Latence max |
|---|---|---|---|
| `GET /api/v1/health` | 5 requêtes | **2.78 ms** | **4.40 ms** |
| `GET /api/v1/organization/overview` | 5 requêtes | **7.28 ms** | **13.07 ms** |
| `GET /api/v1/supervision/overview` | 5 requêtes | **36.72 ms** | **138.47 ms** |
| `GET /api/v1/virtual-office/overview` | 5 requêtes | **36.30 ms** | **108.15 ms** |
| Rafale concurrente `10x GET /api/v1/virtual-office/overview` | 10 requêtes parallèles | — | **187.29 ms** (total rafale) |
| `OutboxService.process_batch(batch_size=50)` | 50 événements en base | — | **6.67 ms** (50 publiés) |

---

## 2. Fiabilité & Résilience vérifiées

- **EventOutbox** : verrouillage concurrent `FOR UPDATE SKIP LOCKED`, backoff exponentiel borné, déduplication LRU `OutboxConsumerDeduplicator` (4096 entrées) et reprise après perte Redis.
- **Reprise après crash** : `RecoveryService.reconcile_after_restart()` bascule les sessions interrompues en `FAILED` sans relance automatique, et `ResourceLock` prévient les conflits d'écriture (`409 Conflict`).
- **SSE & Reconnexion** : `useNexoraEvents` gère `Last-Event-ID` et le backoff de reconnexion ; le frontend bascule automatiquement en 2D si WebGL est indisponible et borne `devicePixelRatio` à `2`.

---

## 3. Limites des tests de performance

- Tests réalisés en local sur un seul nœud (`ASGITransport`, PostgreSQL & Redis locaux) sans trafic réseau WAN ni charge réelle d'agents `agy -p`.
- Le worker `workers/outbox_worker.py` a été testé en appel unitaire/batch, non en daemon continu multi-instances sous forte charge soutenue.
