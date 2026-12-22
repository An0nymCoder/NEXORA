# NEXORA — Audit Final Frontend

- **Stack :** Next.js 15 (`15.5.31`), React 19, TypeScript strict, Tailwind CSS, Three.js (`ssr: false` sur `/virtual-hq`).
- **Pages vérifiées (48 routes buildées) :** `/login`, `/dashboard`, `/awa`, `/awa/plans`, `/missions`, `/missions/[id]`, `/departments/[id]`, `/agents/[id]`, `/skills`, `/collaboration`, `/workflows`, `/governance`, `/supervision`, `/virtual-hq`, `/organization`, `/audit`, `/profile`.
- **BFF (`/api/*`) :** proxy sécurisé vers FastAPI avec cookies HttpOnly, vérifié sur staging réel (`127.0.0.1:3201` → `127.0.0.1:8101`).
- **Qualité :** `tsc --noEmit` (0 erreur), ESLint (`No ESLint warnings or errors`), Vitest (`14` fichiers / `31` tests), Next.js build vert.
