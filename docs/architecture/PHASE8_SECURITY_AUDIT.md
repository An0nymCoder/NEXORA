# NEXORA — Phase 8 : Audit de Sécurité Global

**Date :** 2026-12-22  
**Portée :** Authentification, RBAC, isolation multi-tenant, secrets, fichiers, skills, runtime, outbox et tests négatifs.  
**Limite explicite :** Cet audit couvre la revue du code, la vérification des configurations et l'exécution de tests négatifs automatisés en environnement local isolé ; **aucun test d'intrusion / pénétration externe** n'a été exécuté.

---

## 1. Contrôles réalisés

- **Authentification & Sessions** : hachage Argon2, JWT HS256, révocation Redis sur logout/expiration.
- **RBAC & Protection des endpoints** : tous les endpoints métier (hors `/health` et `/auth/login`) exigent un JWT valide et `require_permission(...)`.
- **Isolation multi-organisation** : `assert_org_access` et `accessible_organization_ids` bloquent l'accès aux ressources d'une autre organisation (`403`/`404`).
- **Protection des secrets** : `build_sanitized_subprocess_env` retire toutes les variables sensibles ; `redact_text()` masque tokens Bearer, clés `sk-`/`AIza`, assignations et mots de passe dans les URL (`://user:pass@`), y compris dans `EventOutbox.last_error`.
- **Fichiers, Path Traversal & Symlinks** : `validate_workspace_path` et `_validate_contained_regular_path` bloquent toute évasion `../` et tout symlink intermédiaire ; `compute_directory_sha256` vérifie l'intégrité des skills `APPROVED` en quarantaine.
- **Runtime & Gouvernance** : binaire unique `/usr/local/libexec/agy/agy`, flags interdits bloqués, `toolPermission="strict"`, `--sandbox --no-server`, `RLIMIT_AS`/`RLIMIT_CPU`, `ANTIGRAVITY_RUNTIME_ENABLED=false`, `ANTIGRAVITY_PLANNING_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `auto_execution_enabled=False`.

---

## 2. Tests négatifs exécutés

Couvert dans `test_phase8_global_audit_and_perf.py`, `test_phase7_9_e2e_scenarios.py`, `test_phase6_6_and_6_7_security.py` et `test_phase5_workflow_governance_security.py` :
- **9 endpoints protégés appelés sans token** → tous rejetés avec `401 Unauthorized`.
- **Actions sensibles appelées par `viewer`** (`awa:analyze`, création mission, `skills/discover`) → rejetées avec `403 Forbidden` + `AuditLog(status="denied")`.
- **Accès inter-organisation** (opérateur d'une org B lisant une mission `nexora`) → bloqué (`403`/`404`).
- **Dépassement budgétaire tokens** → bloqué (`429`).
- **Spécialiste désactivé** → assignation et validation runtime refusées.
- **Fallback LLM non autorisé** → refusé (`GatewayUnavailableError`, 0 appel).

---

## 3. Risques résiduels

- Absence de cgroups v2 / seccomp / isolation réseau dédiés pour l'exécution réelle future de `agy -p`.
- Aucun scan DAST/pentest externe exécuté sur un déploiement exposé sur Internet.
