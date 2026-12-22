# NEXORA — Rapport Final Performance

Mesures réelles observées sur `nexora_test` (`test_phase8_global_audit_and_perf.py`) et `nexora_staging` :
- `GET /api/v1/health` (staging) : PostgreSQL `2.12–3.1 ms`, Redis `0.4–2.38 ms`.
- `GET /api/v1/organization/overview` (`nexora_test`) : moyenne `7.28 ms` (max `13.07 ms`).
- `GET /api/v1/supervision/overview` (`nexora_test`) : moyenne `36.72 ms` (max `138.47 ms`).
- `GET /api/v1/virtual-office/overview` (`nexora_test`) : moyenne `36.30 ms` ; rafale 10x concurrente : `187.29 ms` total.
- `OutboxService.process_batch(50)` : `6.67 ms` pour 50 événements publiés.
- Appels réels Gemini (`gemini-4-hydrogen-low`, `effort=low`) sur staging : `8 001.4 ms` à `21 427.0 ms` par appel.
