# NEXORA — Rapport sur la Gouvernance des Agents

- Le CEO conserve l'autorité exclusive sur les approbations (`governance:approve`, `awa:approve`, `bind_ceo_approval`).
- Awa ne peut ni approuver ses propres plans ni déclencher d'exécution (`auto_execution_enabled=False`).
- Tous les refus RBAC, violations de permissions et décisions CEO sont tracés dans `AuditLog`.
- Verrous actifs vérifiés : `ANTIGRAVITY_PLANNING_ENABLED=false`, `ANTIGRAVITY_RUNTIME_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`.
