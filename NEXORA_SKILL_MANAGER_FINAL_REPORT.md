# NEXORA — Rapport Final Skill Manager

- **Allowlist & Quarantaine :** `skills/registry/allowlist.json`, `SKILLS_QUARANTINE_ROOT`, `SkillImporter` avec vérification anti-symlink et anti-traversal (`_validate_contained_regular_path`).
- **Intégrité SHA-256 :** `compute_directory_sha256` et rétrogradation automatique en `QUARANTINED` si modification détectée (`awa_planning_service.py`).
- **Sélection Awa :** `_load_verified_approved_skills()` exclut tout skill non `APPROVED` ou hors `SKILLS_QUARANTINE_ROOT`.
- **Verrou d'exécution :** `SKILLS_ALLOW_SCRIPT_EXECUTION=False` maintenu ; `SkillExecutionEngine` validé en simulation (`test_phase6_1_to_6_4_engine.py`).
