# NEXORA — Rapport Sauvegarde & Restauration

- Sauvegarde staging vérifiée : `pg_dump -Fc` sur `nexora_staging` (`378K` initial, `394K` pré-test Gemini avec `449` entrées TOC).
- Restauration vérifiée : `pg_restore` sur base temporaire `nexora_staging_restore_check` (`23` agents restaurés et vérifiés, puis base temporaire supprimée).
- Réversibilité Alembic vérifiée : downgrade `20261220_0012` → `20261219_0009` et re-upgrade sur `nexora_test`, plus migration complète `<base>` → `20261220_0012` sur base vierge.
