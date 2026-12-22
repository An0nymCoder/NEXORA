# NEXORA — Préparation du Premier Test Réel Gemini d'Awa (`Readiness`)

**Date :** 2026-12-22  
**Environnement cible :** Staging isolé (`127.0.0.1:8101` / `nexora_staging` sur `127.0.0.1:5443` / Redis `127.0.0.1:6381`)  
**Verrous actuels :** `ANTIGRAVITY_PLANNING_ENABLED=false`, `ANTIGRAVITY_RUNTIME_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `auto_execution_enabled=False`.

---

## 1. Configuration AI Gateway & Awa vérifiée sur Staging

- **Fournisseur :** `antigravity` (`AWA_PLANNER_PROVIDER=antigravity`)
- **Modèle :** `gemini-4-hydrogen-low` (`AWA_PLANNER_MODEL=gemini-4-hydrogen-low`, présent dans `AWA_ALLOWED_ANTIGRAVITY_MODELS`)
- **Effort :** `low` (`AWA_PLANNER_EFFORT=low`)
- **Override client :** désactivé (`AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE=False`)
- **Timeout & Retries :** `AI_PLANNER_TIMEOUT_SECONDS=60`, `AI_PLANNER_RETRY_ATTEMPTS=2`, `AI_MAX_CONVERSATION_TURNS=12`
- **Fallback :** aucun fallback automatique vers Ollama ou un autre modèle (`GatewayUnavailableError` levée si désactivé ou indisponible).

## 2. Authentification Antigravity & Disponibilité

- Binaire protégé présent : `/usr/local/libexec/agy/agy` (`-rwxr-xr-x`, propriétaire `root:root`, `366 908 392` octets, non-symlink).
- Aucun appel `agy -p` n'a été exécuté pendant cette préparation.
- **Note importante :** `AntigravityRuntimeAdapter` s'appuie sur l'authentification locale du binaire Antigravity CLI (`/usr/local/libexec/agy/agy`) et supprime `GEMINI_API_KEY` de l'environnement enfant (`build_sanitized_subprocess_env`). La validité de la session Antigravity côté CLI sera vérifiée uniquement au moment du premier appel autorisé par le CEO.

## 3. Protections anti-exécution & Persistance Staging

- `AwaPlanningService` force `auto_execution_enabled=False`, `tool_permission_policy="strict"` et `dispatched=False` sur toute analyse LLM.
- Les 5 responsables ont `is_executable=False` et les 18 spécialistes ont `is_enabled=False`, `is_executable=False`.
- Persistance vérifiée sur `nexora_staging` : `conversations=1`, `awa_plan_drafts=2` (tests simulés antérieurs).
