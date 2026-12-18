# `workers/local-runtime`

Agent léger installé sur la machine Ubuntu de l'utilisateur (Phase 6).
Initie une connexion **sortante sécurisée** vers le backend central, n'exécute que des jobs inscrits dans une allowlist stricte dans un répertoire isolé, et transfère les fichiers via URL signées S3/MinIO.
