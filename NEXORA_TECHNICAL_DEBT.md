# NEXORA — Dette Technique & Éléments Restants

1. **Conteneurisation OS active du Runtime** : `runtime-sandbox.Dockerfile` et `seccomp-nexora-runtime.json` sont prêts mais non intégrés comme wrapper daemon pour `agy -p`.
2. **Grille tarifaire Gemini officielle** : `AI_MODEL_PRICING_JSON` est vide (`cost_status="unavailable"`) pour ne pas inventer de tarifs USD.
3. **Skills des 18 spécialistes** : fiches YAML créées, mais skills individuels non encore importés/approuvés en quarantaine.
4. **E2E Playwright contre backend staging réel** : les 5 tests Playwright s'exécutent contre `mock-api-server.mjs` (le staging réel a été validé par scripts HTTP/BFF/SSE/Outbox).
5. **Base `nexora_dev`** : volontairement maintenue en `20261219_0009` en attente d'autorisation CEO.
