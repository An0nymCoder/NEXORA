# NEXORA — Préparation à la Production

- **Prêt techniquement :** architecture, API, BFF, migrations `20261220_0012`, worker Outbox, sauvegardes/restauration, garde-fous budgétaires, RBAC et documentation complète.
- **Restant à finaliser avant production :**
  1. Domaine, reverse proxy HTTPS/TLS, rotation de logs et supervision systemd/Docker des services.
  2. Conteneurisation OS active (cgroups v2 / seccomp / réseau) pour `agy -p`.
  3. Migration `nexora_dev` (ou base cible) vers `20261220_0012` sur accord CEO.
  4. Grille tarifaire officielle Gemini (`AI_MODEL_PRICING_JSON`) si plafond financier USD souhaité.
  5. Validation `TC-04` & `TC-05` réels et E2E Playwright sur staging réel.
