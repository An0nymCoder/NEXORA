# NEXORA — Phase 9 : Fiabilisation des Workers & EventOutbox

**Date :** 2026-12-22  
**Composants :** [outbox.py](file:///home/an0nymcoder/Documents/NEXORA/apps/api/app/modules/events/outbox.py), [outbox_worker.py](file:///home/an0nymcoder/Documents/NEXORA/workers/outbox_worker.py).

---

## 1. Améliorations Phase 9

- **Détection des événements bloqués** : `OutboxService.detect_stuck_entries(stale_after_seconds=300)` identifie les entrées `pending` dépassant le seuil d'âge pour déclencher une alerte.
- **Health check & télémétrie worker** : `OutboxWorkerHealth` et `get_worker_health()` dans `workers/outbox_worker.py` suivent `started_at`, `last_tick_at`, `last_success_at`, `iterations`, `total_claimed`, `consecutive_errors` et `running`.
- **Arrêt propre & redémarrage** : gestion `SIGINT`/`SIGTERM`, boucle bornable via `max_iterations` pour les tests, réinitialisation propre de `running=False` en bloc `finally`.
- **Masquage des secrets** : `redact_text()` appliqué sur les erreurs de publication dans `EventOutbox.last_error` et dans les logs du worker.

---

## 2. Matrice des tests des workers et de l'Outbox

| Scénario testé | Preuve | Résultat |
|---|---|---|
| Insertion atomique `EventRecord` + `EventOutbox` | `test_phase6_0_outbox.py` | **Passé** |
| Consommation concurrente `FOR UPDATE SKIP LOCKED` | `test_phase6_0_outbox.py` | **Passé** |
| Erreur Redis + backoff exponentiel + reprise | `test_phase7_9_e2e_scenarios.py` (`test_scenario_g`) | **Passé** |
| Masquage des mots de passe URL dans `last_error` | `test_phase7_1_outbox_redacts_secret_in_last_error` | **Passé** |
| Détection d'événements bloqués (`stale_after_seconds`) | `test_phase9_2_outbox_stuck_detection_dedup_and_worker_loop` | **Passé** |
| Déduplication LRU (`OutboxConsumerDeduplicator`) | `test_phase9_2_outbox_stuck_detection_dedup_and_worker_loop` | **Passé** |
| Boucle continue `run_worker_loop` + `get_worker_health()` | `test_phase9_2_outbox_stuck_detection_dedup_and_worker_loop` (2 itérations) | **Passé** |
| Charge batch 50 événements (6.67 ms) | `test_phase8_performance_controlled_api_and_outbox_benchmarks` | **Passé** |
