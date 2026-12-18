# Documentation des Variables d'Environnement

Toutes les variables sont regroupées dans `.env.example` avec des valeurs locales fictives. Copier vers `.env` uniquement au démarrage de la Phase 1.

| Variable | Obligatoire | Exemple local (`.env.example`) | Usage |
|---|---|---|---|
| `NEXORA_ENV` | Oui | `local` | Environnement (`local`, `staging`, `production`) |
| `NEXORA_LOG_LEVEL` | Non | `INFO` | Verbosité des logs structurés |
| `NEXORA_WEB_PORT` | Oui | `3200` | Port du serveur frontend Next.js |
| `NEXORA_API_PORT` | Oui | `8100` | Port du serveur API FastAPI |
| `NEXORA_POSTGRES_PORT` | Oui | `5442` | Port hôte exposé pour PostgreSQL NEXORA |
| `NEXORA_REDIS_PORT` | Oui | `6380` | Port hôte exposé pour Redis NEXORA |
| `NEXORA_MINIO_API_PORT` | Optionnel | `9010` | Port API S3 MinIO (si `--profile storage`) |
| `NEXORA_MINIO_CONSOLE_PORT` | Optionnel | `9011` | Port console web MinIO |
| `NEXT_PUBLIC_API_BASE_URL` | Oui | `http://localhost:8100/api/v1` | URL API consommée par le navigateur |
| `NEXT_PUBLIC_SSE_URL` | Oui | `http://localhost:8100/api/v1/events/stream` | Flux SSE consommé par le frontend |
| `API_CORS_ORIGINS` | Oui | `http://localhost:3200` | Origines CORS autorisées |
| `AUTH_JWT_SECRET` | Oui (Phase 1+) | *placeholder dev* | Clé de signature des sessions (à régénérer aléatoirement) |
| `POSTGRES_DB` / `USER` / `PASSWORD` | Oui | `nexora_dev` | Identifiants de la base PostgreSQL locale |
| `DATABASE_URL` | Oui | `postgresql+psycopg://...@localhost:5442/nexora_dev` | Chaîne de connexion SQLAlchemy/Alembic |
| `REDIS_URL` | Oui | `redis://localhost:6380/0` | Connexion Redis |
| `STORAGE_BACKEND` | Oui | `minio` | Adaptateur stockage (`minio`, `s3`, `local_dev`) |
| `S3_ENDPOINT_URL` / `ACCESS_KEY` / `SECRET_KEY` / `BUCKET_*` | Si S3/MinIO | `http://localhost:9010` | Configuration stockage compatible S3 |
| `AI_DEFAULT_PROVIDER` | Oui | `ollama` | Fournisseur IA actif par défaut |
| `AI_MONTHLY_BUDGET_USD` | Oui | `0` | Plafond mensuel global de dépense IA |
| `OLLAMA_BASE_URL` / `OLLAMA_DEFAULT_MODEL` | Si `ollama` | `http://localhost:11434` / `llama3.2` | Adaptateur IA local de test |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` | Optionnel | *(vide)* | Clés fournisseurs cloud (jamais exposées au frontend) |
| `EXTERNAL_SKILLS_ROOT` | Phase 4 | `/home/an0nymcoder/Documents/Skills` | Emplacement externe du catalogue de skills Antigravity |
| `SKILLS_ALLOW_SCRIPT_EXECUTION` | Oui | `false` | Interdit par défaut l'exécution de scripts issus des skills |
| `LOCAL_RUNTIME_ENABLED` | Oui | `false` | Active la passerelle Local Runtime (Phase 6) |
| `LOCAL_RUNTIME_SHARED_TOKEN` | Phase 6 | *placeholder dev* | Jeton d'appairage du worker Ubuntu |

> **Règle de sécurité :** aucune variable préfixée par `NEXT_PUBLIC_` ne doit contenir de secret, jeton ou clé API.
