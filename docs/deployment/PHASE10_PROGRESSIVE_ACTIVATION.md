# NEXORA — Phase 10 : Procédures d'Activation Progressive (Étapes A à F)

**Principe directeur :** Aucune autorisation pour une étape ne vaut autorisation pour la suivante. Le CEO valide explicitement chaque palier.

---

| Étape | Entrée | Actions autorisées | Tests obligatoires | Réussite / Échec | Arrêt & Rollback | Autorisation |
|---|---|---|---|---|---|---|
| **A — Infrastructure** | Accord déploiement staging | Migrer staging (`0012`), démarrer PostgreSQL, Redis, `outbox_worker.py`, sandbox | `health`, `alembic check`, smoke outbox, sandbox | Vert / Erreur BDD/Redis | `docker compose down` + `pg_restore` | **CEO** |
| **B — Awa** | Étape A verte | Passer `ANTIGRAVITY_PLANNING_ENABLED=true` (budget strict) | Protocole Awa 1..14 (`gemini-4-hydrogen-low`, `effort=low`) | JSON valide + `auto_execution_enabled=False` / Erreur budget ou dérive | `ANTIGRAVITY_PLANNING_ENABLED=false` | **CEO (explicite Awa)** |
| **C — Responsables** | Étape B verte | Passer `is_executable=True` 1 responsable à la fois (`moussa` d'abord) | Test fonctionnel + test RBAC/sandbox | Livrable conforme / Violation ou timeout | `is_executable=False` + `terminate_agent(force=True)` | **CEO (individuelle)** |
| **D — Spécialistes** | Responsable C vert + skills `APPROVED` | Passer `is_enabled=True` puis `is_executable=True` 1 par 1 | Test fonctionnel + test sécurité spécialiste | Livrable conforme / Échec sandbox | `is_executable=False`, `is_enabled=False` | **CEO (individuelle)** |
| **E — Collaboration** | ≥2 agents autorisés | Tests délégation, messages, `ResourceLock`, vagues DAG | Scénarios inter-départements + reprise | Zéro conflit / Blocage ou erreur | `terminate_agent` + `reconcile_after_restart` | **CEO** |
| **F — Exploitation** | Étapes A–E vertes | Surveillance budgets, logs JSON, alertes Outbox, sauvegardes | Revue métriques & sauvegardes | Stabilité continue / Dérive | Retour état sécurisé | **CEO (finale)** |
