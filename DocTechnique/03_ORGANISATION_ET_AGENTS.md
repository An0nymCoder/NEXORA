# 03 — Organisation et agents

## 1. Organisation cible
- Founder & CEO : utilisateur humain.
- Awa : Secrétaire Générale et coordinatrice centrale.
- Team Development.
- Team Audiovisual.
- Team Social Media.
- Team Opportunities.

Le nombre exact et les noms des agents spécialisés doivent être confirmés depuis le document d'organisation original avant initialisation définitive.

## 2. Phase 1
Cinq agents IA :
- Awa — coordination générale.
- Responsable Development.
- Responsable Audiovisual.
- Responsable Social Media.
- Responsable Opportunities.

Le CEO reste humain et n'est pas compté comme agent.

## 3. Phase 2 — rôles spécialisés prévus
### Development
- Development Lead
- Software Analyst
- UI/UX Designer
- Developer
- QA Engineer

### Audiovisual
- Head of Audiovisual
- Creative Director
- Scriptwriter
- Video Researcher
- Video Editor
- Motion Designer
- Thumbnail Designer

### Social Media
- Head of Social Media
- Strategist
- Community Manager
- Copywriter
- Social Media Analyst

### Opportunities
- Head of Business Development
- Lead Researcher
- Business Analyst
- LinkedIn Manager
- Outreach Specialist

Cette liste est une base de rôles issue du cadrage disponible ; le comptage final doit être aligné sur le document source.

## 4. Responsabilités d'Awa
Awa :
1. reçoit la demande du CEO ;
2. clarifie les objectifs si nécessaire ;
3. analyse la demande et identifie les départements utiles ;
4. prépare un brief et un plan ;
5. signale les risques, coûts et validations nécessaires ;
6. soumet le plan au CEO lorsque la politique l'exige ;
7. délègue aux responsables ;
8. suit l'avancement et les dépendances ;
9. arbitre les conflits de priorité dans les limites autorisées ;
10. consolide les livrables et prépare le rapport final.

Awa ne peut pas contourner les politiques de sécurité ni approuver une action à la place du CEO lorsque son approbation est requise.

## 5. Contrat d'un agent
Chaque agent possède :
- identifiant stable ;
- nom d'affichage ;
- rôle et département ;
- description de responsabilité ;
- instructions système versionnées ;
- capacités et skills autorisés ;
- outils autorisés ;
- fournisseur et modèle configurables ;
- limites de coût et de durée ;
- état : disponible, occupé, en attente, erreur, désactivé ;
- historique des missions et résultats.

## 6. Communication hiérarchique
CEO → Awa → Responsable de département → Spécialistes.

La communication inter-départements passe par Awa ou par une délégation explicitement autorisée. Les agents ne doivent pas créer de boucles de délégation. Toute délégation a un parent, un objectif, une échéance éventuelle et un plafond de ressources.

## 7. États d'un agent
`idle`, `working`, `waiting_approval`, `blocked`, `error`, `offline`, `disabled`.

L'état affiché dans le bureau virtuel doit refléter le statut réel du backend.
