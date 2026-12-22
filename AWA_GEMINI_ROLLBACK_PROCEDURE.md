# NEXORA — Procédure de Rollback & Arrêt d'Urgence (Test Gemini Awa)

**Environnement :** Staging (`127.0.0.1:8101` / `127.0.0.1:5443`)

---

## 1. Arrêt immédiat des appels Gemini (Rollback rapide)

Si un appel Gemini dépasse les attentes, consomme trop de tokens, retourne des erreurs répétées ou présente un comportement non conforme :

1. **Verrouiller immédiatement la planification LLM** dans `.env.staging` :
   ```env
   ANTIGRAVITY_PLANNING_ENABLED=false
   ANTIGRAVITY_RUNTIME_ENABLED=false
   SKILLS_ALLOW_SCRIPT_EXECUTION=False
   ```
2. **Redémarrer uniquement le processus API staging** (`127.0.0.1:8101`).
3. **Vérifier l'état verrouillé** :
   ```bash
   curl -sf http://127.0.0.1:8101/api/v1/awa/llm/status
   # Attendu : "planning_llm_enabled": false, "mission_runtime_enabled": false
   ```
4. **Terminer tout éventuel sous-processus `agy` orphelin** (par `PGID` si nécessaire) et vérifier `ps aux | grep agy`.

## 2. Restauration de la base `nexora_staging` (si nécessaire)

```bash
set -a && source .env.staging && set +a
PGPASSWORD="$STAGING_POSTGRES_PASSWORD" pg_restore -c -h 127.0.0.1 -p 5443 -U nexora_staging -d nexora_staging /tmp/pre_gemini_test.dump
```

*`nexora_dev` (`127.0.0.1:5442`) n'est jamais affectée par cette procédure.*
