# `infrastructure/storage`

Couche de stockage objet compatible S3 (MinIO optionnel via `--profile storage` en dev sur les ports `9010`/`9011`).
Conserve les livrables et fichiers uploadés ; accès uniquement via URL signées temporaires et métadonnées en PostgreSQL.
