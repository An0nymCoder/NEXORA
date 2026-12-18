# 15 — Décisions et hypothèses

## Décisions de base retenues
- Nom : NEXORA.
- Le projet est à construire depuis zéro.
- Interface web accessible depuis Internet.
- Siège virtuel isométrique/3D inspiré du rendu de référence.
- Awa est la coordinatrice centrale.
- Quatre départements : Development, Audiovisual, Social Media, Opportunities.
- Phase 1 : Awa et quatre responsables de département.
- Phase 2 : spécialistes par département.
- Autonomie encadrée avec validation humaine pour actions sensibles.
- Architecture hybride : backend central et worker local facultatif.
- Skills déjà installés dans Antigravity ; archive fournie comme référence pour inventaire et import.
- Le CEO démarre seul ; prévoir des comptes collaborateurs et permissions.

## Hypothèses techniques proposées
- Next.js / TypeScript pour le frontend.
- FastAPI / Python pour l'API et le moteur d'agents.
- PostgreSQL comme base principale.
- Docker pour les environnements.
- Worker local Ubuntu pour certains traitements.
- Couche d'abstraction multi-fournisseurs IA.

Ces choix sont des recommandations, pas des contraintes irréversibles.

## Points à confirmer avant production
1. Fournisseurs IA et modèles effectivement accessibles par API.
2. Clés API disponibles et plafonds budgétaires.
3. Noms définitifs des responsables et agents.
4. Nombre final d'agents spécialisés selon l'organigramme de référence.
5. Hébergeur, domaine, budget et exigences de disponibilité.
6. Politique de conservation et confidentialité des fichiers.
7. Liste exacte des outils installés sur la machine locale.
8. Capacité du Local Runtime à accéder aux logiciels nécessaires.

## Première règle de développement
Ne pas commencer par créer vingt-trois agents autonomes. Commencer par un flux vertical fonctionnel avec Awa, un responsable, une mission, une validation et un livrable. Ajouter les autres rôles ensuite sur le même moteur.
