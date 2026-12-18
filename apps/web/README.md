# `apps/web` — Interface Web NEXORA

- **Stack** : Next.js 15 (App Router), React 19, TypeScript strict, Tailwind CSS, Framer Motion, Vitest.
- **Port local dédié** : `3200` (`127.0.0.1`).
- **Pages Phase 1** :
  - `/login` : connexion CEO réelle via `/api/auth/login` (cookie `httpOnly`).
  - `/dashboard` : protégé par middleware + vérification session serveur ; état réel API/PostgreSQL/Redis, départements, 5 leads Phase 1 et états vides explicites pour missions/approbations.
  - `/profile` : protégé ; identité CEO, métadonnées JWT et déconnexion avec révocation Redis.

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
