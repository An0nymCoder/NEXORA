# NEXORA — Rapport de Fiabilité

- `EventOutbox` transactionnel (`FOR UPDATE SKIP LOCKED`, backoff exponentiel, `detect_stuck_entries()`, `OutboxConsumerDeduplicator`).
- Worker autonome `workers/outbox_worker.py` validé en daemon live sur staging (`28` événements publiés, `0` échec, `0` en attente).
- `RecoveryService.reconcile_after_restart()` et `ResourceLock` (`409 Conflict`) validés.
- `AiBudgetService` durci contre les dépassements de réservation et appels concurrents.
