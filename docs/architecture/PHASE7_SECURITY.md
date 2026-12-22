# NEXORA — Phase 7 : Sécurité & Gouvernance

**Date :** 2026-12-22  
**Périmètre :** Isolation runtime, sandboxing, secrets, RBAC, gouvernance CEO et Skill Manager.

---

## 1. Contrôles de sécurité vérifiés

1. **Verrous d'exécution globale** :
   - `ANTIGRAVITY_PLANNING_ENABLED=false`
   - `ANTIGRAVITY_RUNTIME_ENABLED=false`
   - `SKILLS_ALLOW_SCRIPT_EXECUTION=False`
   - `auto_execution_enabled=False` sur tous les brouillons et plans Awa.
2. **Isolation des sous-processus** :
   - Aucun appel shell (`shell=True` interdit).
   - Binaire strictement validé (`AUTHORIZED_ANTIGRAVITY_BINARY = /usr/local/libexec/agy/agy`, non-symlink).
   - Flags interdits bloqués (`--dangerously-skip-permissions`, `--server`, `--hub`, `--remote-agent`, `--remote-control`).
   - Mode `toolPermission="strict"` et `--sandbox --no-server` obligatoires.
   - Limites POSIX `RLIMIT_AS` et `RLIMIT_CPU` via `apply_posix_resource_limits`.
3. **Protection des secrets** :
   - `build_sanitized_subprocess_env` retire toutes les clés sensibles avant exécution d'un sous-processus.
   - `redact_text()` (`apps/api/app/core/logging.py`) masque les tokens Bearer, clés `sk-`/`AIza`, assignations `password=/secret=/token=/api_key=` et mots de passe dans les URL (`://user:pass@`).
   - `OutboxService.process_batch()` applique `redact_text()` avant d'enregistrer `EventOutbox.last_error`.
4. **RBAC & Isolation multi-organisations** :
   - Un utilisateur `viewer` reçoit `403 Forbidden` sur les actions sensibles (`awa:analyze`, approbation de gouvernance, exécution) avec journalisation `AuditLog(status="denied")`.
   - `assert_org_access` bloque tout accès inter-organisation non autorisé.
5. **Gouvernance & Skill Manager** :
   - Seul le CEO peut approuver un plan (`ExecutionEngineService.bind_ceo_approval`), lié par `plan_checksum` SHA-256 et `plan_version`.
   - `SkillExecutionEngine` vérifie allowlist, statut `APPROVED`, intégrité SHA-256 de la copie en quarantaine et anti-traversal des arguments, tout en maintenant `SKILLS_ALLOW_SCRIPT_EXECUTION=False`.

---

## 2. Recommandations pré-activation réelle

- Déployer une isolation conteneurisée dédiée (cgroups v2, profil seccomp, namespace réseau egress-restricted) autour du worker d'exécution avant de passer `ANTIGRAVITY_RUNTIME_ENABLED=true`.
- Conserver `toolPermission="strict"` et la séparation stricte entre `nexora_dev` et `nexora_test`.
