# NEXORA — Audit Final de Sécurité

- Authentification Argon2 + JWT HS256 + révocation Redis.
- RBAC strict (`require_permission`), isolation multi-organisation (`assert_org_access`), `AuditLog` immuable.
- Masquage des secrets (`build_sanitized_subprocess_env`, `redact_text` incluant URL `://user:pass@`).
- Protection fichiers & skills (anti-traversal, anti-symlink, SHA-256 quarantaine).
- Verrous globaux actifs : `ANTIGRAVITY_PLANNING_ENABLED=false`, `ANTIGRAVITY_RUNTIME_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `auto_execution_enabled=False`.
- *Limite :* aucun pentest externe ni scan DAST sur domaine public exécuté.
