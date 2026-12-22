# NEXORA — Rapport Final Virtual Headquarters

- **Données réelles PostgreSQL :** `VirtualOfficeService` agrège `Agent`, `Mission`, `CollaborationRequest`, `RuntimeSession`, `AwaPlanDraft` avec isolation multi-organisation.
- **Distinction explicite simulé vs exécutable :** `VirtualAgentRepresentation.is_executable` reflète la base (`Non (verrouillé)` pour les 23 agents actuellement).
- **3D/2D & SSE :** chargement différé Three.js, fallback 2D automatique si WebGL absent, synchronisation temps réel via `useNexoraEvents` (`Last-Event-ID`).
- **Validation :** `test_phase7_virtual_office.py`, `phase7-virtual-hq.test.tsx`, `phase7-virtual-hq.spec.ts` (mock API) et `GET /api/virtual-office/overview` sur staging réel.
