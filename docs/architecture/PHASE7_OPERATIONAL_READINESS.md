# NEXORA — Phase 7 : Operational Readiness & Runtime

**Statut :** Prêt pour validation technique contrôlée (exécution réelle verrouillée)  
**Verrous actifs :** `ANTIGRAVITY_PLANNING_ENABLED=false`, `ANTIGRAVITY_RUNTIME_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `auto_execution_enabled=False`.

---

## 1. Audit de préparation opérationnelle (7.1)

| Domaine | État | Mécanisme vérifié | Réserves / Limites |
|---|---|---|---|
| **Antigravity Runtime** | Audité & Durci | `AntigravityRuntimeAdapter` : binaire unique `/usr/local/libexec/agy/agy` (pas de symlink), `--sandbox --no-server --output-format stream-json`, `toolPermission=strict`, `start_new_session=True`, `apply_posix_resource_limits` (`RLIMIT_AS`, `RLIMIT_CPU`). | Pas de cgroups/seccomp/namespace réseau OS dédiés en Phase 7. |
| **RuntimeManager** | Audité | Machine à états stricte (`CREATED -> VALIDATING -> READY -> STARTING -> RUNNING <-> PAUSED -> TERMINAL`), blocage explicite si `ANTIGRAVITY_RUNTIME_ENABLED=false` ou `is_executable=False`. | — |
| **ProcessSupervisor** | Audité | Suivi `PID`/`PGID`, heartbeats, détection dépassement mémoire/CPU/sortie/idle/budget, arrêt `os.killpg`. | État en mémoire (réconcilié en base via `RecoveryService`). |
| **Système de fichiers** | Audité | `validate_workspace_path` interdit toute évasion hors `NEXORA_WORKSPACES_ROOT` et interdit le montage direct de la racine partagée. | — |
| **Gestion des secrets** | Audité & Durci | `build_sanitized_subprocess_env` supprime `JWT_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `*_API_KEY`, `*_SECRET*`, `*_TOKEN*`, `*_PASSWORD*`. `redact_text()` masque désormais également les mots de passe dans les URL (`://user:pass@`). | — |
| **RBAC & Multi-org** | Audité | `require_permission(...)` + `assert_org_access()` / `accessible_organization_ids()` sur toutes les routes Phase 5–7. | — |
| **Journaux & Traçabilité** | Audité | `JsonLogFormatter` avec `correlation_id`, `redact_sensitive()`, `AuditLog` immuable et `EventRecord`. | — |
| **EventOutbox & Worker** | Audité & Durci | `OutboxService.process_batch()` avec `FOR UPDATE SKIP LOCKED`, backoff exponentiel, `OutboxConsumerDeduplicator`, masquage des secrets dans `last_error`, worker autonome `workers/outbox_worker.py`. | Worker daemon non lancé en continu pendant les tests. |
| **Reprise après incident** | Audité | `RecoveryService.reconcile_after_restart()` bascule les sessions `STARTING/RUNNING/PAUSED` en `FAILED` (`PROCESS_INTERRUPTED_ON_RESTART`) sans relance automatique, et `ResourceLock` prévient les écritures concurrentes (`409 Conflict`). | — |
| **Migrations Alembic** | Audité | Chaîne linéaire `0001` → `20261220_0012 (head)` validée sur `nexora_test`. `nexora_dev` laissée intacte en `20261219_0009`. | Application manuelle requise sur `nexora_dev` après autorisation CEO. |

---

## 2. Intégration Antigravity Runtime (7.2)

- **Configuration** : `ANTIGRAVITY_BINARY_PATH=/usr/local/libexec/agy/agy`, `RUNTIME_MAX_CONCURRENT_SESSIONS=2`, `RUNTIME_DEFAULT_TIMEOUT_SECONDS=60`, `RUNTIME_MAX_OUTPUT_BYTES=524288`, `RUNTIME_MAX_MEMORY_MB=512`, `RUNTIME_MAX_PROCESSES=8`, `RUNTIME_REQUIRED_TOOL_PERMISSION=strict`.
- **Amélioration Phase 7 (`antigravity_adapter.py`)** :
  - Support optionnel de `resource_limits: ResourceLimits` avec application `preexec_fn=apply_posix_resource_limits` lors du `asyncio.create_subprocess_exec`.
  - Masquage systématique des erreurs de spawn via `redact_text()`.
- **Smoke tests contrôlés** : validés avec doubles contrôlés (`FakeAgentRuntime` et `_FakeSubprocess` NDJSON) dans `apps/api/tests/test_phase7_1_to_7_3_readiness_runtime_gateway.py`, sans jamais invoquer `agy -p`.
