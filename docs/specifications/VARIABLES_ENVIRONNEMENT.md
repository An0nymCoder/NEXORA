# Documentation des Variables d'Environnement

Toutes les variables sont regroupées dans `.env.example` avec des valeurs locales fictives. Copier vers `.env` en local sans jamais le commiter.

| Variable | Obligatoire | Exemple local (`.env.example`) | Usage |
|---|---|---|---|
| `APP_ENV` | Oui | `local` | Environnement (`local`, `staging`, `production`) |
| `APP_NAME` | Oui | `NEXORA` | Nom applicatif |
| `LOG_LEVEL` | Oui | `INFO` | Niveau de logs structurés (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `NEXORA_WEB_PORT` | Oui | `3200` | Port du serveur frontend Next.js |
| `NEXORA_API_PORT` | Oui | `8100` | Port du serveur API FastAPI |
| `NEXORA_POSTGRES_PORT` | Oui | `5442` | Port hôte exposé pour PostgreSQL NEXORA |
| `NEXORA_REDIS_PORT` | Oui | `6380` | Port hôte exposé pour Redis NEXORA |
| `NEXORA_MINIO_API_PORT` | Optionnel | `9010` | Port API S3 MinIO (si `--profile storage`) |
| `NEXORA_MINIO_CONSOLE_PORT` | Optionnel | `9011` | Port console web MinIO |
| `NEXT_PUBLIC_APP_NAME` | Oui | `NEXORA` | Nom affiché côté navigateur |
| `NEXT_PUBLIC_API_BASE_URL` | Oui | `http://localhost:8100/api/v1` | URL API consommée par le navigateur |
| `CORS_ORIGINS` | Oui | `["http://localhost:3200","http://127.0.0.1:3200"]` | Liste JSON ou CSV des origines CORS autorisées |
| `JWT_SECRET_KEY` | Oui | *secret >= 32 octets* | Clé de signature JWT (refusée si trop courte/par défaut hors tests) |
| `JWT_ALGORITHM` | Oui | `HS256` | Algorithme JWT (`HS256`, `HS384`, `HS512`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Oui | `60` | Durée de validité du jeton d'accès (minutes) |
| `CEO_EMAIL` | Oui | `ceo@nexora.dev` | Adresse email du compte CEO initial |
| `CEO_FULL_NAME` | Oui | `Founder & CEO` | Nom affiché du CEO initial |
| `CEO_INITIAL_PASSWORD` | Bootstrap | *mot de passe fort local* | Mot de passe utilisé uniquement lors de l'initialisation si le compte CEO n'existe pas |
| `DATABASE_URL` | Oui | `postgresql+asyncpg://...@127.0.0.1:5442/nexora_dev` | Chaîne de connexion SQLAlchemy async (`asyncpg`) |
| `REDIS_URL` | Oui | `redis://127.0.0.1:6380/0` | Connexion Redis (santé + révocation JWT) |
| `AGENTS_ROSTER_PATH` | Oui | `agents/roster.json` | Chemin vers le référentiel des agents Phase 1/2 |
| `STORAGE_BACKEND` | Phase 3+ | `minio` | Adaptateur stockage (`minio`, `s3`, `local_dev`) |
| `AI_DEFAULT_PROVIDER` | Phase 3+ | `antigravity` | Fournisseur AI Gateway par défaut (`antigravity`, `ollama`) |
| `AI_DEFAULT_MODEL` | Phase 4.4 | `gemini-4-hydrogen-low` | Modèle IA par défaut côté AI Gateway |
| `AWA_PLANNER_PROVIDER` | Phase 4.4 | `antigravity` | Fournisseur dédié à l'intelligence conversationnelle d'Awa |
| `AWA_PLANNER_MODEL` | Phase 4.4 | `gemini-4-hydrogen-low` | Modèle configurable utilisé par Awa (`--model`) |
| `AWA_PLANNER_EFFORT` | Phase 4.4 | `low` | Niveau d'effort de raisonnement (`none` à `max`) |
| `AI_PLANNER_TIMEOUT_SECONDS` | Phase 4.4 | `60` | Délai maximal d'attente par appel LLM d'Awa |
| `AI_PLANNER_RETRY_ATTEMPTS` | Phase 4.4 | `2` | Nombre maximal de tentatives de récupération JSON/réseau |
| `AI_MAX_CONVERSATION_TURNS` | Phase 4.4 | `12` | Plafond de tours par conversation Awa |
| `AI_MONTHLY_BUDGET_USD` | Phase 4.5 | `0` | Budget mensuel USD par organisation (`0` = désactivé). Exige une tarification dans `AI_MODEL_PRICING_JSON` (ou Ollama local), sinon l'appel est refusé |
| `AI_MONTHLY_TOKEN_LIMIT` | Phase 4.5 | `0` | Plafond mensuel de tokens par organisation (`0` = désactivé), vérifié atomiquement dans PostgreSQL |
| `AI_RESERVATION_TTL_SECONDS` | Phase 4.5 | `180` | Durée de vie d'une réservation avant récupération automatique (30–3600) |
| `AI_DEFAULT_RESERVATION_TOKENS` | Phase 4.5 | `4096` | Enveloppe de tokens réservée par appel LLM |
| `AI_MODEL_PRICING_JSON` | Phase 4.5 | `{}` | Tarifs explicites `{"provider:model":{"input_per_1m_usd":x,"output_per_1m_usd":y}}`. Aucun prix n'est jamais inventé ; absent = coût indisponible |
| `AWA_ALLOW_CLIENT_PROVIDER_OVERRIDE` | Phase 4.5 | `false` | Autorise (restrictivement) les overrides client provider/model/effort |
| `AWA_ALLOWED_ANTIGRAVITY_MODELS` / `AWA_ALLOWED_OLLAMA_MODELS` | Phase 4.5 | liste interne | Modèles acceptables en override (JSON ou CSV) |
| `OLLAMA_PLANNING_ENABLED` | Phase 4.5 | `false` | Active la planification Awa via Ollama lorsqu'il n'est pas le fournisseur configuré |
| `ANTIGRAVITY_PLANNING_ENABLED` | Phase 4.4 | `false` | Autorise uniquement les appels LLM pour la planification conversationnelle |
| `OLLAMA_BASE_URL` | Optionnel | `http://127.0.0.1:11434` | URL de l'adaptateur local Ollama |
| `OLLAMA_DEFAULT_MODEL` | Optionnel | `llama3.2` | Modèle par défaut pour l'adaptateur Ollama |
| `EXTERNAL_SKILLS_ROOT` | Phase 4 | `/home/an0nymcoder/Documents/Skills` | Emplacement externe du catalogue de skills Antigravity |
| `SKILLS_ALLOWLIST_PATH` | Phase 4.2 | `skills/registry/allowlist.json` | Chemin vers la liste blanche des 77 skills autorisés |
| `SKILLS_QUARANTINE_ROOT` | Phase 4.2 | `var/skills_quarantine` | Répertoire confiné de quarantaine des skills importés |
| `SKILLS_ALLOW_SCRIPT_EXECUTION` | Oui | `false` | Interdit par défaut l'exécution de scripts issus des skills |
| `ANTIGRAVITY_BINARY_PATH` | Phase 4.1 | `/usr/local/libexec/agy/agy` | Chemin strictement autorisé du binaire protégé Antigravity CLI |
| `ANTIGRAVITY_RUNTIME_ENABLED` | Phase 4.1 | `false` | Active l'exécution runtime Antigravity (désactivé par défaut en Phase 4.1) |
| `NEXORA_WORKSPACES_ROOT` | Phase 4.1 | `var/workspaces` | Racine confinée des workspaces isolés par mission |
| `RUNTIME_MAX_CONCURRENT_SESSIONS` | Phase 4.1 | `2` | Nombre maximal de sessions runtime concurrentes |
| `RUNTIME_DEFAULT_TIMEOUT_SECONDS` | Phase 4.1 | `60` | Délai d'exécution maximal par défaut d'une session runtime |
| `RUNTIME_MAX_OUTPUT_BYTES` | Phase 4.1 | `524288` | Plafond de sortie stdout/stderr par session runtime |
| `RUNTIME_REQUIRED_TOOL_PERMISSION` | Phase 4.1 | `strict` | Politique `toolPermission` exigée pour toute exécution Antigravity |
| `LOCAL_RUNTIME_ENABLED` | Oui | `false` | Active la passerelle Local Runtime (Phase 6) |

> **Règle de sécurité :** aucune variable préfixée par `NEXT_PUBLIC_` ne doit contenir de secret, jeton ou clé API.

> **Lint Ruff (AUD-08)** : les 8 erreurs E501 préexistantes des migrations 0001–0003 sont traitées par une dérogation `per-file-ignores` limitée à E501 et à ces trois fichiers (`apps/api/pyproject.toml`). Les migrations déjà appliquées sont immuables ; le code applicatif et les migrations 0004+ restent soumis à la règle des 100 colonnes.

## Phase 5 — Aucune nouvelle variable

La Phase 5 (collaboration, orchestration, délégation, workflows, gouvernance, supervision) ne
nécessite aucune nouvelle variable d'environnement. Elle réutilise `DATABASE_URL`, `REDIS_URL`
et la configuration JWT/session existante. Les deux drapeaux suivants restent strictement à
`false` et ne sont jamais modifiés par le code Phase 5 :

```dotenv
ANTIGRAVITY_RUNTIME_ENABLED=false
ANTIGRAVITY_PLANNING_ENABLED=false
```
