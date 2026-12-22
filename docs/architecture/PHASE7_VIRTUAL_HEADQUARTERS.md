# NEXORA — Architecture Phase 7 : Virtual Headquarters (Siège Virtuel)

> **Statut opérationnel :** Interface interactive 3D/2D connectée aux données PostgreSQL et SSE de NEXORA, **strictement en lecture/visualisation** avec exécution réelle verrouillée (`ANTIGRAVITY_RUNTIME_ENABLED=false`, `ANTIGRAVITY_PLANNING_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `auto_execution_enabled=false`).

---

## 1. Vision
Le Siège Virtuel (`/virtual-hq`) offre au CEO une représentation spatiale multi-étages, interactive et temps réel de l'organisation NEXORA : ses départements, ses 5 responsables actifs, ses 18 spécialistes désactivés, ses collaborations, ses salles de réunion, son centre de supervision et son laboratoire R&D préparatoire.

## 2. Architecture générale
- **Backend FastAPI (`apps/api`)** :
  - `app/schemas/virtual_office.py` : schémas Pydantic (`VirtualOfficeOverview`, `VirtualAgentRepresentation`, `VirtualAgentDetail`, `VirtualMeetingRoom`, `VirtualDepartmentSummary`, `VirtualOfficeActivityResponse`).
  - `app/services/virtual_office_service.py` : agrégation PostgreSQL multi-organisation (`assert_org_access`, `accessible_organization_ids`), mapping explicite des 10 états visuels (`resolve_visual_state`), réutilisation de `SupervisionService`.
  - `app/api/v1/endpoints/virtual_office.py` : endpoints REST protégés par `require_permission("supervision:read")`.
- **BFF Next.js (`apps/web/src/app/api/virtual-office/*`)** :
  - `overview/route.ts`, `agents/[id]/route.ts`, `activity/route.ts` utilisant `proxyToBackend`.
- **Frontend Next.js 15 + React 19 (`apps/web/src/components/virtual-hq/*`)** :
  - `VirtualHqView.tsx` : orchestrateur client, bascule `3D / 2D`, sélecteur d'étage, fallback WebGL automatique, abonnement SSE (`useNexoraEvents`).
  - `VirtualHqScene3D.tsx` : scène WebGL Three.js chargée paresseusement (`next/dynamic(..., { ssr: false })`) avec `OrbitControls`, raycasting, transitions caméra et libération WebGL complète au démontage.
  - `VirtualHqFloorplan2D.tsx` : plan architectural 2D responsive (mobile/tablette, mode 2D manuel ou fallback si WebGL indisponible).
  - `VirtualHqInspector.tsx` : inspecteur contextuel couvrant les 9 vues (Vue générale, CEO Office, Awa Office, Department View, Agent Profile, Meeting Room, Collaboration Hub, Operations Center, R&D Laboratory).

## 3. Modèle des espaces (3 étages)
Les coordonnées et volumes architecturaux sont définis de façon déclarative dans `VIRTUAL_HQ_SPACES` (`virtual_office_service.py`) sans migration SQL inutile :
- **Étage 0** : `Operations Center`, `Collaboration Hub`, `Salle Stratégie`, `Salle Architecture`, `Salle Gouvernance`.
- **Étage 1** : `CEO Office`, `Awa Office`, `Technical Department` (Moussa), `Marketing Department` (Fatou), `Administration Department` (Aminata), `Research Department` (Cheikh).
- **Étage 2** : `R&D Laboratory` (zones préparatoires : Intelligence Artificielle, Machine Learning, Modèles spécialisés, Automatisation, Recherche expérimentale — sans projets ni modèles inventés).

## 4. Modèle des agents et états visuels
`resolve_visual_state()` mappe explicitement les faits PostgreSQL (`Agent`, `Mission`, `CollaborationRequest`, `RuntimeSession`, `AwaPlanDraft`) vers 10 états visuels :
- `AVAILABLE`, `PLANNING`, `WORKING`, `COLLABORATING`, `WAITING`, `PAUSED`, `COMPLETED`, `FAILED`, `OFFLINE`, `DISABLED`.
- Un agent désactivé (`is_enabled=False`) reste toujours `DISABLED` ; un agent `offline` reste `OFFLINE` ; l'état n'est jamais déduit de la position spatiale.

## 5. Choix technologique 3D (Three.js vs React Three Fiber)
L'évaluation avec Next.js 15 (`15.5.31`) et React 19 (`19.0.0`) a conduit à retenir **`three` + `@types/three`** (avec `OrbitControls` et raycasting natif) plutôt que `@react-three/fiber` v8 (incompatibilité peer-dependency React 19) :
- Zéro conflit de réconciliateur React 19.
- Chargement différé (`ssr: false`), empreinte mémoire maîtrisée, nettoyage explicite des géométries/matériaux/contexte WebGL.
- Fallback 2D automatique si WebGL est absent (mobile restreint, headless, tests jsdom).

## 6. APIs & Temps réel (SSE)
- `GET /api/v1/virtual-office/overview`
- `GET /api/v1/virtual-office/departments`
- `GET /api/v1/virtual-office/agents`
- `GET /api/v1/virtual-office/agents/{agent_id}`
- `GET /api/v1/virtual-office/rooms`
- `GET /api/v1/virtual-office/activity`
- Temps réel : réutilise `useNexoraEvents` (`/api/events/stream`, `Last-Event-ID`, reconnexion bornée, rafraîchissement ciblé sur événements `mission.*`, `agent.*`, `collaboration.*`, `governance.*`, `workflow.*`, `awa.*`).

## 7. Sécurité, Performance & Limites
- **Sécurité** : toutes les routes exigent JWT + permission `supervision:read` + isolation par `organization_id`. Aucun bouton n'active le Runtime ni n'exécute d'agent.
- **Performance** : `dynamic(..., { ssr: false })` pour isoler `three` du bundle SSR, `devicePixelRatio` borné à `2`, mode 2D par défaut sous `768px`, aucune boucle de polling agressif.
- **Limites** : les salles de réunion reflètent uniquement les `CollaborationRequest` actives en base ; le laboratoire R&D reste préparatoire ; l'exécution réelle des agents demeure verrouillée (Phase 6/7).
