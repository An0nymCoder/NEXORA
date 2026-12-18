# `core/memory`

Gestion des trois niveaux de mémoire (`mission`, `agent`, `organisation`) appuyés sur PostgreSQL comme source de vérité et `pgvector` pour la recherche sémantique ciblée (Phase 4+).
Sépare les faits confirmés des hypothèses et exclut tout secret de l'indexation vectorielle.
