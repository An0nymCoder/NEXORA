# NEXORA — Phase 9 : Dossier de Lancement & Plan d'Activation Contrôlée

**Date :** 2026-12-22  
**Statut :** Dossier opérationnel prêt — **aucune étape d'activation ou de déploiement exécutée sans autorisation explicite du CEO**.

---

## 1. Plan du premier lancement contrôlé (11 étapes)

| Étape | Description | Critère d'entrée | Critère de sortie |
|---|---|---|---|
| **1. Vérification environnement** | Contrôle ports (`check_ports.sh`), PostgreSQL `20261220_0012`, Redis, cgroups/seccomp | Accord CEO | Health check `200 OK`, `alembic check` vert |
| **2. Vérification permissions** | Audit RBAC, rôles `ceo`/`viewer`, `is_executable=False` | Étape 1 | Tests négatifs RBAC verts |
| **3. Vérification quotas & budgets** | Configuration `AI_MONTHLY_BUDGET_USD` et `AI_MONTHLY_TOKEN_LIMIT` | Étape 2 | Réservation/blocage budget vérifié |
| **4. Validation config Gemini** | `provider=antigravity`, `model=gemini-4-hydrogen-low`, `effort=low` | Étape 3 | Smoke test AI Gateway validé |
| **5. Préparation d'Awa** | Activation ciblée `ANTIGRAVITY_PLANNING_ENABLED=true` (Awa uniquement, sans exécution) | Étape 4 + accord CEO | Awa produit un plan validé avec `auto_execution_enabled=False` |
| **6. Tests préalables Runtime** | Smoke test conteneurisé cgroups/seccomp avec `FakeAgentRuntime` puis binaire protégé | Étape 5 | Limites CPU/RAM/FD respectées, arrêt propre |
| **7. Activation progressive responsables** | Passer `is_executable=True` un responsable à la fois (`moussa` en premier) | Étape 6 + accord CEO | 1 mission supervisée réussie sans incident |
| **8. Validation individuelle spécialistes** | Import/SHA-256 skills `APPROVED`, tests fonctionnels/sécurité unitaires | Étape 7 + accord CEO | Spécialiste activé unitairement |
| **9. Tests de collaboration** | Flux inter-agents + livrables + supervision + SSE | Étape 7 | Collaboration tracée et sans conflit `ResourceLock` |
| **10. Procédure arrêt d'urgence** | Basculer `ANTIGRAVITY_RUNTIME_ENABLED=false` + `terminate_agent(force=True)` | À tout moment | Tous processus `PGID` terminés |
| **11. Retour état sécurisé** | `reconcile_after_restart()`, remettre `is_executable=False`, vérifier `pg_dump` | Incident / décision CEO | État `FAILED` tracé, aucune relance auto |

---

## 2. Procédures opérationnelles résumées

- **Démarrage** : `./scripts/check_ports.sh && docker compose up -d postgres redis`, lancer API (`uvicorn app.main:app --host 127.0.0.1 --port 8100`), lancer `python3 workers/outbox_worker.py`, lancer `apps/web` (`npm run start`).
- **Arrêt normal** : `SIGTERM` sur `uvicorn`, `outbox_worker.py` (arrêt propre après itération), `next`, puis `docker compose down`.
- **Arrêt d'urgence** : passer `ANTIGRAVITY_RUNTIME_ENABLED=false` et `ANTIGRAVITY_PLANNING_ENABLED=false`, appeler `/api/v1/execution/recovery/reconcile`, couper les processus actifs (`kill -TERM -<PGID>`).
- **Sauvegarde & Restauration** : `pg_dump -Fc` avant toute migration ; `pg_restore -c` ou `alembic downgrade` en cas de rollback.

---

## 3. Matrice des risques opérationnels

| Risque | Probabilité | Impact | Mitigation | Statut |
|---|---|---|---|---|
| Exécution hors sandbox | Faible | Critique | `validate_binary_path`, `--sandbox`, cgroups/seccomp | **Atténué** |
| Dépassement budgétaire Gemini | Moyenne | Élevé | `AiBudgetService` atomique + `effort=low` | **Atténué** |
| Perte d'événements SSE | Faible | Moyen | `EventOutbox` transactionnel + `detect_stuck_entries` | **Atténué** |
| Migration `nexora_dev` défaillante | Faible | Élevé | `pg_dump` obligatoire + downgrade testé `0012 -> 0009` | **Atténué** |
