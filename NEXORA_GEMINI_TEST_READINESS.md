# NEXORA — Préparation des Prochains Tests Gemini (`TC-04` & `TC-05`)

- **Prérequis technique corrigé :** `AiBudgetService` empêche désormais tout dépassement silencieux de `AI_MONTHLY_TOKEN_LIMIT` grâce à l'estimation pré-appel et au high-watermark historique.
- **Consommation observée sur `TC-01..03` :** `12 358` à `20 398` tokens/appel (moyenne `~17 530`).
- **Action requise du CEO pour exécuter `TC-04` et `TC-05` :** autoriser explicitement un nouveau plafond mensuel (ex. `100 000` tokens sur `nexora_staging`) et la réouverture temporaire de `ANTIGRAVITY_PLANNING_ENABLED=true`.
