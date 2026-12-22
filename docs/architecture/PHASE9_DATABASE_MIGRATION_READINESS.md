# NEXORA — Phase 9 : Préparation des Migrations de Production

**Date :** 2026-12-22  
**Règle respectée :** `nexora_dev` **non modifiée** (restée en `20261219_0009`).

---

## 1. État comparatif des bases

| Base | Révision Alembic | Tables publiques | État |
|---|---|---|---|
| `nexora_dev` | `20261219_0009` | 35 | Intacte (en attente d'autorisation CEO) |
| `nexora_test` | `20261220_0012 (head)` | 39 | Validée, 0 dérive (`alembic check` vert) |

---

## 2. Matrice de validation des migrations

| Test de migration exécuté | Cible | Résultat |
|---|---|---|
| Downgrade `20261220_0012` → `20261219_0009` | `nexora_test` | **Passé** |
| Upgrade `20261219_0009` → `20261220_0012 (head)` | `nexora_test` | **Passé** |
| `alembic check` post-upgrade | `nexora_test` | **Passé** (`No new upgrade operations detected.`) |
| Migration depuis base vierge `<base>` → `20261220_0012` | `nexora_test_fresh` (temporaire, supprimée après test) | **Passé** (`alembic check` vert) |

---

## 3. Procédure de migration de `nexora_dev` (à exécuter uniquement sur accord CEO)

1. **Sauvegarde préalable obligatoire** :
   ```bash
   pg_dump -Fc -U "$POSTGRES_USER" -h 127.0.0.1 -p 5442 "$POSTGRES_DB" > backup_pre_0012_$(date +%Y%m%d_%H%M%S).dump
   ```
2. **Application des migrations `0010` → `0012`** :
   ```bash
   cd apps/api && .venv/bin/alembic upgrade head
   ```
3. **Vérification post-migration** :
   ```bash
   cd apps/api && .venv/bin/alembic current && .venv/bin/alembic check
   ```
4. **Rollback en cas d'anomalie** :
   ```bash
   cd apps/api && .venv/bin/alembic downgrade 20261219_0009
   # Ou restauration complète via pg_restore -c
   ```
