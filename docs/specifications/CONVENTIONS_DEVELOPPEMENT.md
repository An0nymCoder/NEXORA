# Conventions de Développement

## 1. Principes généraux

- **Phasage de référence** : `DocTechnique/14_ROADMAP.md` fait foi (Phases 0 à 8).
- **Tranche verticale d'abord** : privilégier un flux complet simple et observable avant la multiplication des agents ou la 3D avancée.
- **Source de vérité** : PostgreSQL détient tous les états métier ; Redis est éphémère ; S3/MinIO conserve les binaires.

## 2. Backend Python (FastAPI & `core/`)

- **Version cible** : Python `3.12+`.
- **Typage & validation** : typage strict sur toutes les interfaces publiques ; schémas Pydantic v2 pour entrées/sorties API et plans générés par les agents.
- **Formatage & lint (à configurer en Phase 1)** : `ruff` (lint + format) et `pytest` (tests).
- **Horodatage & IDs** : UUIDv4/v7 pour les clés primaires ; dates stockées et échangées en **UTC** (ISO 8601).
- **Imports internes** : le code exécutable Python sera structuré proprement en Phase 1 afin d'éviter les tirets dans les noms de paquets importés (`apps/api`, `nexora_core`, etc.), tout en conservant la lisibilité de l'arborescence.

## 3. Frontend Web (`apps/web/`)

- **Stack** : Next.js (App Router), React, TypeScript strict (`strict: true`), Tailwind CSS, Framer Motion.
- **Interface 3D** : Three.js / React Three Fiber réservé à la Phase 7 ; utiliser d'abord des vues structurées (dashboard, listes, cartes) et une vue bureau 2D/isométrique fidèle à `Doc/NEXORA — Bureau des agents.html`.
- **Accessibilité** : toute information visuelle du bureau virtuel doit disposer d'une vue alternative en liste/tableau.

## 4. Convention Git & Commits

- Branches courtes et explicites : `feat/...`, `fix/...`, `docs/...`, `chore/...`.
- Messages de commit conventionnels : `chore(init): ...`, `feat(api): ...`, `fix(web): ...`, `docs(...): ...`.
- Interdiction absolue de commiter des secrets, fichiers `.env`, dumps de base, logs ou binaires temporaires.

## 5. Traçabilité et Qualité

- Toute transition de statut de mission doit être validée côté serveur et émettre un événement métier + une trace d'audit si sensible.
- Aucun livrable ne peut être marqué `completed` sans critères d'acceptation vérifiés.
