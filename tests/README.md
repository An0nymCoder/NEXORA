# `tests` — Stratégie de Tests NEXORA

Organisation prévue à partir de la Phase 1 (selon `DocTechnique/13_TESTS_ET_QUALITE.md`) :
- `unit/` : transitions d'état, permissions, gouvernance, sélection de skills, budgets.
- `integration/` : PostgreSQL, Redis, S3/MinIO, AI Gateway (Ollama), SSE.
- `contracts/` : schémas OpenAPI, adaptateurs fournisseurs et contrat Local Runtime.
- `e2e/` : parcours CEO complet (`demande -> plan -> approbation -> délégation -> livrable -> audit`).
- `security/` : contrôle d'accès, injection de prompt, isolation workspace et absence de fuite de secrets.
