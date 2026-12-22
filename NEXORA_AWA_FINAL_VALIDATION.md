# NEXORA — Validation Finale d'Awa

- **Rôle :** Secrétaire Générale · Chief of Staff IA (`agents/management/awa.yaml`, `is_enabled=True`, `is_executable=False`).
- **Tests réels exécutés (Gemini `gemini-4-hydrogen-low`, `effort=low`) :** `TC-01` (simple), `TC-02` (ambiguë + 4 clarifications), `TC-03` (complexe 4 départements + DAG `[0, 1]`).
- **Tests en attente d'autorisation CEO :** `TC-04` (contraintes contradictoires) et `TC-05` (DAG dépendant) suite au blocage `HTTP 429` sur le plafond de 50 000 tokens.
- **Gouvernance :** `auto_execution_enabled=False`, ne peut pas s'auto-approuver, approbation CEO requise (`PENDING_CEO_APPROVAL`).
- **Planning Gemini actuellement désactivé :** `ANTIGRAVITY_PLANNING_ENABLED=false`.
