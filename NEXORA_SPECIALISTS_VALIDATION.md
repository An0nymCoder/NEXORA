# NEXORA — Validation des 18 Spécialistes

- Tous les 18 spécialistes (`4` Development, `6` Audiovisual, `4` Social Media, `4` Opportunities) disposent d'une fiche YAML individuelle (`agents/<dept>/<slug>.yaml`) alignée avec `agents/roster.json` et PostgreSQL (`test_phase9_4_eighteen_specialist_yamls_and_db_consistency`).
- Tous conservent **`is_enabled=False`** et **`is_executable=False`** ; toute tentative d'assignation ou de validation runtime est refusée (`test_scenario_f_disabled_specialist_refused`).
- Détail complet par spécialiste : [PHASE9_SPECIALISTS_VALIDATION.md](file:///home/an0nymcoder/Documents/NEXORA/docs/architecture/PHASE9_SPECIALISTS_VALIDATION.md).
