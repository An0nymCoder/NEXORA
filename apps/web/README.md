# `apps/web` — Interface Web NEXORA

- **Stack** : Next.js 15 (App Router), React 19, TypeScript strict, Tailwind CSS, Framer Motion, Vitest.
- **Port local dédié** : `3200` (`127.0.0.1`).
- **Pages Phases 1 à 4** :
  - `/login`, `/profile`
  - `/dashboard` : organigramme hiérarchique, santé services, suivi opérationnel réel des missions, accès Awa et flux SSE.
  - `/awa`, `/awa/plans`, `/missions`, `/missions/[id]`, `/organization`, `/departments/[id]`, `/agents/[id]`, `/audit`, `/skills`.
- **Pages Phase 5** :
  - `/supervision` : supervision des orchestrations/vagues, attribution des leads, compteurs réels.
  - `/collaboration` : messages inter-agents structurés et demandes de collaboration.
  - `/workflows` : étapes DAG, transitions de préparation et historique.
  - `/governance` : demandes CEO, décisions et actions mission (bloquer/débloquer/annuler).
  - Toutes les vues consomment les routes BFF same-origin sous `/api/*` et le flux SSE.

## Commandes

```bash
# Depuis /home/an0nymcoder/Documents/NEXORA/apps/web
npm run typecheck
npm test
npx eslint src
npm run build
npm run dev      # Développement sur http://127.0.0.1:3200
npm run start    # Production sur http://127.0.0.1:3200
```
