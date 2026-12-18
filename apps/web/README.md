# `apps/web` — Interface Web NEXORA

- **Stack** : Next.js 15 (App Router), React 19, TypeScript strict, Tailwind CSS, Framer Motion, Vitest.
- **Port local dédié** : `3200` (`127.0.0.1`).
- **Pages Phases 1 à 3** :
  - `/login`, `/profile`
  - `/dashboard` : organigramme hiérarchique, santé services, suivi opérationnel réel des missions, accès Awa et flux SSE.
  - `/awa` : conversations persistées avec Awa, propositions de plans structurés (`Simulation contrôlée Phase 3`), création/délégation de missions et rapport factuel.
  - `/missions` et `/missions/[id]` : centre de missions filtrable, machine à états, dépendances/sous-tâches, livrables et historique.
  - `/organization`, `/departments/[id]`, `/agents/[id]`, `/audit`.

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
