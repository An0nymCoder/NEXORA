# NEXORA — Phase 10 : Préparation des 18 Spécialistes

**Date :** 2026-12-22  
**Statut :** Tous **`is_enabled=False`**, **`is_executable=False`** (aucun spécialiste activé).

---

## 1. Conformité vérifiée (10.6)

- Les 18 fiches YAML (`agents/<dept>/<slug>.yaml`), `agents/roster.json` et la table PostgreSQL `agents` sont 100 % alignés (`test_phase9_4_eighteen_specialist_yamls_and_db_consistency`).
- **Skills** : `SKILLS_ALLOW_SCRIPT_EXECUTION=False` ; aucun skill non approuvé ou hors `SKILLS_QUARANTINE_ROOT` n'est sélectionnable ; vérification SHA-256 obligatoire via `SkillImporter` / `SkillExecutionEngine`.

## 2. Procédure d'activation individuelle d'un spécialiste (Étape D)

1. Vérifier que le responsable hiérarchique (`moussa`, `fatou`, `aminata` ou `cheikh`) est déjà validé et actif.
2. Importer, auditer (SHA-256) et approuver via CEO les skills nécessaires au spécialiste.
3. Obtenir l'autorisation explicite du CEO pour ce spécialiste précis.
4. Passer `is_enabled=True` puis `is_executable=True`, exécuter son test fonctionnel et son test de sécurité dans le sandbox.
5. En cas d'échec, repasser `is_executable=False` et `is_enabled=False`.
