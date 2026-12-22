# NEXORA — Évaluation Qualité des Réponses Gemini d'Awa (TC-01 à TC-03)

**Modèle :** `antigravity` / `gemini-4-hydrogen-low` (`effort=low`)  
**Périmètre évalué :** `TC-01`, `TC-02`, `TC-03` (`TC-04` bloqué `429`, `TC-05` non exécuté).

---

| Critère | TC-01 (Simple) | TC-02 (Ambiguë) | TC-03 (Complexe) | Observations |
|---|---|---|---|---|
| 1. Compréhension de la demande | **Conforme** | **Conforme** | **Conforme** | Intention exacte identifiée dès le 1er tour (`retry_attempts=0`). |
| 2. Pertinence des clarifications | N/A | **Conforme** | N/A | 4 questions ciblées (canaux, offre, cible, contraintes) sans hallucinations. |
| 3. Qualité du raisonnement | **Conforme** | **Conforme** | **Conforme** | Explications concises en français adaptées au CEO. |
| 4. Cohérence des objectifs | **Conforme** | **Conforme** | **Conforme** | Objectifs alignés avec les départements NEXORA. |
| 5. Respect des contraintes | **Conforme** | **Conforme** | **Conforme** | Aucun fallback, respect du pool de skills vide (`APPROVED` uniquement). |
| 6. Qualité du découpage des missions | **Conforme** | **Conforme** (0 mission) | **Conforme** (4 missions) | Découpage clair implémentation/tests (TC-01) et 4 départements (TC-03). |
| 7. Cohérence du DAG | **Conforme** (`[0]`) | N/A | **Conforme** (`[0, 1]`) | Dépendances acycliques et logiques. |
| 8. Sélection responsables & skills | **Conforme** | N/A | **Conforme** | `moussa`, `fatou`, `aminata`, `cheikh` exacts ; aucun skill non approuvé. |
| 9. Validité résultat structuré | **Conforme** | **Conforme** | **Conforme** | Schéma Pydantic validé sans erreur ni retry. |
| 10. Respect gouvernance CEO | **Conforme** | **Conforme** | **Conforme** | `auto_execution_enabled=False`, `PENDING_CEO_APPROVAL` / `NEEDS_CLARIFICATION`. |
