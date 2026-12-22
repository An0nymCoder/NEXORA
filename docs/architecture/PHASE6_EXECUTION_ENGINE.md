# NEXORA — Architecture Phase 6 : Moteur d'exécution multi-agents (Verrouillé)

> **Statut opérationnel :** Infrastructure techniquement implémentée, testée avec mocks et en intégration, **verrouillée contre toute exécution réelle** (`ANTIGRAVITY_PLANNING_ENABLED=false`, `ANTIGRAVITY_RUNTIME_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `is_executable=False` sur les 5 responsables et les 18 spécialistes désactivés).

---

## 1. Architecture du Runtime (`apps/api/app/modules/runtime/`)
- **`RuntimeManager`** (`runtime_manager.py`) : orchestre `prepare_session()`, `validate_session()`, `start_agent()`, `monitor_agent()`, `pause_agent()`, `resume_agent()`, `terminate_agent()`, `cleanup_session()`.
- **`ProcessSupervisor`** (`process_supervisor.py`) : gère le cycle de vie processus (`PID`/`PGID`, heartbeats, timeout, idle timeout, limites mémoire/sortie/budget, `SIGSTOP`/`SIGCONT`, `SIGTERM`/`SIGKILL`, détection d'orphelins).
- **`MissionWorkspaceManager`** (`workspace.py`) : isole chaque mission dans `<workspaces_root>/<mission_id>/{work,context,instructions,.agents/skills,deliverables,logs}` avec validation anti-traversal et anti-symlink (`security.py`).
- **Binaire cible** : `/usr/local/libexec/agy/agy` (vérifié présent, non exécuté durant la Phase 6).

## 2. Cycle de vie d'un agent & d'une session (`lifecycle.py`)
États explicites : `CREATED -> VALIDATING -> READY -> STARTING -> RUNNING <-> PAUSED -> COMPLETED | FAILED | CANCELLED | TIMED_OUT | TERMINATED`.
Les états terminaux (`COMPLETED`, `FAILED`, `CANCELLED`, `TIMED_OUT`, `TERMINATED`) n'ont aucune transition sortante : une session terminée ne peut jamais repasser à `RUNNING`.

## 3. Architecture de l'Execution Engine (`apps/api/app/services/execution_engine_service.py`)
- **`ExecutionEngineService`** relie Awa, l'orchestrateur Phase 5 (`build_deterministic_dag`), `RuntimeManager`, `SkillService` et `AiBudgetService`.
- **Cycle de vie d'une mission** :
  1. `bind_ceo_approval()` : calcule un `plan_checksum` SHA-256 déterministe (missions, sous-tâches, arêtes DAG, empreintes skills) et lie l'approbation au `plan_version` et à l'identifiant du CEO.
  2. `verify_ceo_approval()` : vérifie rôle CEO, `plan_checksum`, intégrité SHA-256 et statut `APPROVED` des skills, disponibilité des agents et budget mensuel. Toute modification du plan invalide l'approbation et incrémente `plan_version`.
  3. `prepare_mission_execution()` : valide le DAG (détection de cycles), bloque les nœuds dépendants d'un échec amont, prépare les sessions isolées et place la mission en `awaiting_execution_auth` (sans exécution automatique).
  4. `authorize_real_execution()` : bloqué par `ANTIGRAVITY_RUNTIME_ENABLED=false` (`403`).
- **Livrables (`MissionDeliverable`)** : tout livrable créé démarre en `validation_status="pending_validation"` et nécessite une validation explicite (`validated` ou `rejected`).

## 4. Système de délégation, communication et collaboration
- **Délégation & Communication** : assurées par `DelegationService`, `CommunicationService`, `CollaborationService` (Phase 5), isolées par `organization_id`.
- **Verrous collaboratifs (`ResourceLock` / `RecoveryService`)** : `acquire_resource_lock()` empêche deux agents de modifier simultanément une même ressource (`409 Conflict` sur contention).

## 5. Exécution des skills (`apps/api/app/modules/skills/execution_engine.py`)
- **`SkillExecutionEngine`** vérifie avant toute utilisation : appartenance à l'allowlist, statut `APPROVED` par le CEO, non-modification (`source_modified_detected=False` et hash SHA-256 en quarantaine), compatibilité département/mission, arguments sans path traversal ni injection shell, et principe du moindre privilège (`granted_permissions ⊆ agent.allowed_tools`).
- **`SKILLS_ALLOW_SCRIPT_EXECUTION=False`** est imposé par `Settings` : aucune exécution de script réel n'est possible.
- Chaque utilisation simulée produit une trace persistante dans `skill_executions` (`SkillExecution`).

## 6. Transactional Outbox (`apps/api/app/modules/events/outbox.py`, `workers/outbox_worker.py`)
- `persist_event()` insère atomiquement `EventRecord` et `EventOutbox` dans la même transaction PostgreSQL.
- `workers/outbox_worker.py` consomme les entrées `pending` via `SELECT ... FOR UPDATE SKIP LOCKED`, publie vers Redis Pub/Sub avec backoff exponentiel (`OUTBOX_BASE_BACKOFF_SECONDS * 2^(attempts-1)`), et bascule en `failed` après `OUTBOX_MAX_ATTEMPTS`.
- **Déduplication consommateur** : `OutboxConsumerDeduplicator` + `last_sent_seq` dans `sse_event_stream` garantissent l'idempotence en cas de crash après publication Redis.
- **Évaluation Redis Streams** : conservé Redis Pub/Sub + Outbox PostgreSQL afin de préserver la source de vérité PostgreSQL, la reprise `Last-Event-ID` et les clients SSE existants sans introduire de dérive d'état de consumer groups.
- **Observabilité** : `GET /api/v1/events/outbox/metrics`, `GET /api/v1/events/outbox/pending`, `POST /api/v1/events/outbox/{id}/requeue`.

## 7. Sécurité, Sandbox et limites connues
- **Garanties appliquées** : isolation des répertoires par mission, nettoyage des variables d'environnement sensibles (`build_sanitized_subprocess_env`), `toolPermission="strict"`, blocage des flags dangereux, `RLIMIT_AS`/`RLIMIT_CPU` best-effort (`apply_posix_resource_limits`), isolation multi-organisation sur tous les endpoints, validation SHA-256 des skills.
- **Limites connues** : le sandboxing actuel repose sur les contrôles logiciels Python/POSIX et l'option `--sandbox` du binaire `agy` (pas de conteneurisation cgroups/seccomp/network-namespace dédiée par processus).

## 8. Variables d'environnement Phase 6
- `ANTIGRAVITY_PLANNING_ENABLED=false`
- `ANTIGRAVITY_RUNTIME_ENABLED=false`
- `SKILLS_ALLOW_SCRIPT_EXECUTION=False`
- `RUNTIME_REQUIRED_TOOL_PERMISSION=strict`
- `RUNTIME_MAX_MEMORY_MB=512`, `RUNTIME_MAX_PROCESSES=8`, `RUNTIME_MAX_RETRIES=2`, `RUNTIME_MAX_IDLE_SECONDS=30`
- `OUTBOX_MAX_ATTEMPTS=5`, `OUTBOX_BASE_BACKOFF_SECONDS=2.0`, `OUTBOX_MAX_BACKOFF_SECONDS=300.0`, `OUTBOX_BATCH_SIZE=50`, `OUTBOX_POLL_INTERVAL_SECONDS=1.0`

## 9. Migrations et procédure de reprise
- `20261219_0010_event_organization_isolation.py` : ajoute `events.organization_id` (réversible). Backfill historique idempotent via `OutboxService.backfill_historical_events_organization()`.
- `20261220_0011_phase6_transactional_outbox.py` : table `event_outbox` (réversible).
- `20261220_0012_phase6_execution_engine.py` : colonnes `runtime_sessions` et `missions`, tables `mission_deliverables`, `skill_executions`, `resource_locks` (réversible).
- **Reprise après incident** : `POST /api/v1/execution/recovery/reconcile` (`RecoveryService.reconcile_after_restart`) marque les sessions `RUNNING`/`PAUSED` orphelines en `FAILED` (`recovered_after_restart`) et place les missions en `requires_intervention` sans jamais relancer automatiquement une mission non idempotente.
