# `apps/web` — Interface Web NEXORA

- **Stack** : Next.js 15 (App Router), React 19, TypeScript strict, Tailwind CSS, Framer Motion, Vitest.
- **Port local dédié** : `3200` (`127.0.0.1`).
- **Pages Phases 1 & 2** :
  - `/login` : connexion CEO réelle via `/api/auth/login` (cookie `httpOnly`).
  - `/dashboard` : organigramme hiérarchique (`CEO -> Awa [Direction transversale] -> 4 départements opérationnels -> 18 spécialistes désactivés`), état réel services et flux SSE temps réel.
  - `/organization` : administration de l'organisation et référentiel complet des 23 agents.
  - `/departments/[id]` : détails, modification autorisée avec confirmation et suppression protégée.
  - `/agents/[id]` : fiche agent complète, édition métadonnées autorisées, exclusions/gouvernance verrouillées.
  - `/audit` : consultation paginée et filtrable de `audit_logs`, rafraîchie via SSE.
  - `/profile` : identité CEO, session JWT active et déconnexion révocable.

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
