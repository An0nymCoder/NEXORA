# `core/orchestration`

Orchestration des workflows et machines à états de mission persistées dans PostgreSQL (Phase 3).
Temporal n'est pas utilisé au démarrage ; la reprise et l'idempotence reposent sur les états en base et Redis.
