# Architecture Antigravity Runtime — Phase 4.1

## 1. Chaîne d'exécution gouvernée

```text
CEO (Humain)
  -> Awa (Secrétaire Générale IA)
  -> NEXORA Backend (FastAPI / PostgreSQL / Redis / RBAC / MissionService)
  -> AgentRuntimePort (abstraction métier)
  -> AntigravityRuntimeAdapter (asyncio.create_subprocess_exec, shell=False)
  -> /usr/local/libexec/agy/agy (CLI protégée root:root 0755, profil AppArmor `agy`)
  -> Workspace isolé par mission (work/, context/, instructions/, .agents/skills/, deliverables/, logs/)
  -> Résultats + traces normalisées -> RuntimeService -> PostgreSQL + Redis SSE
```

## 2. Contrats (`AgentRuntimePort` & schémas Pydantic)

- `apps/api/app/modules/runtime/port.py` définit `AgentRuntimePort` :
  - `identify() -> RuntimeIdentity`
  - `start_session(request) -> RuntimeSessionHandle`
  - `stream_events(handle) -> AsyncIterator[RuntimeEvent]`
  - `get_status(session_id) -> RuntimeSessionStatus`
  - `interrupt_session(session_id, reason=...) -> bool`
  - `get_result(session_id) -> RuntimeExecutionResult`
  - `run(request) -> RuntimeExecutionResult`
- `apps/api/app/schemas/runtime.py` valide strictement (`extra="forbid"`) `RuntimeInstructionRequest`, `RuntimeEvent`, `RuntimeExecutionResult`, `RuntimeSessionSummary` et `RuntimeStatusResponse`.

## 3. Sécurité & gouvernance appliquées

- **Binaire exclusif** : seul `/usr/local/libexec/agy/agy` est autorisé (`validate_binary_path`).
- **Options CLI forcées** : `--sandbox`, `--no-server`, `--disable-slash-commands`, `--output-format stream-json`, `--print-timeout`, `--settings '{"toolPermission":"strict","agentMode":""}'`, `--add-dir <workspace>/work`.
- **Incompatibilités bloquées** : `--mode plan` + `--disable-slash-commands` refusé à la validation ; `--dangerously-skip-permissions` et drapeaux libres interdits.
- **Contrôle en vol** :
  - Si `init.permission_mode == "always-proceed"`, la session est immédiatement interrompue (`PERMISSION_MODE_VIOLATION`).
  - Si `stderr` contient `Terminal sandbox unavailable`, la session échoue avec `SANDBOX_UNAVAILABLE` sans contournement.
  - Les secrets backend NEXORA (`JWT_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `CEO_INITIAL_PASSWORD`, etc.) sont purgés de l'environnement enfant (`build_sanitized_subprocess_env`).
  - Concurrence bornée par `asyncio.Semaphore`, limite d'octets (`max_output_bytes`) et terminaison complète du groupe de processus (`SIGTERM` puis `SIGKILL`) pour éviter tout processus orphelin.

## 4. Workspaces isolés et persistance SSE

- `MissionWorkspaceManager` (`apps/api/app/modules/runtime/workspace.py`) crée par mission un répertoire confiné sous `NEXORA_WORKSPACES_ROOT` et bloque toute traversée `..` ou lien symbolique sortant.
- `RuntimeService` (`apps/api/app/services/runtime_service.py`) persiste l'état des sessions dans la table PostgreSQL `runtime_sessions` (migration `20261218_0004`), normalise les événements `runtime.*` (`runtime.session_started`, `runtime.progress`, `runtime.tool_requested`, `runtime.permission_required`, `runtime.error`, `runtime.session_completed`, `runtime.session_interrupted`) dans `events` et les diffuse via Redis Pub/Sub vers SSE.
- `FakeAgentRuntime` (`apps/api/app/modules/runtime/fake_runtime.py`) permet les tests unitaires et d'intégration sans appel LLM ni consommation de quota Antigravity, en marquant systématiquement `is_simulated=True`.
