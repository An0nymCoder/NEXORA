# 09 — Interface et expérience utilisateur

## 1. Direction visuelle
Conserver l'identité du rendu de référence fourni : siège virtuel isométrique, départements identifiables, agents représentés dans leurs espaces et interactions visuelles. Améliorer animations, détails des bureaux et feedback des activités sans sacrifier lisibilité ni performance.

## 2. Espaces
- Dashboard CEO.
- Siège virtuel.
- Vue département.
- Fiche complète d'agent.
- Centre de missions.
- Projets.
- Approbations.
- Fichiers et livrables.
- Rapports.
- Paramètres, fournisseurs IA et catalogue skills.

## 3. Dashboard CEO
Indicateurs :
- agents actifs / indisponibles ;
- projets en cours ;
- missions par statut ;
- décisions en attente ;
- alertes et blocages ;
- opportunités et revenus uniquement si données vérifiables ;
- coûts IA et consommation ;
- productivité et délais.

Ne pas afficher des chiffres simulés comme des données réelles. Les indicateurs doivent provenir des événements et tables opérationnels.

## 4. Fiche agent
- identité, rôle et département ;
- état et activité actuelle ;
- conversation ;
- historique des missions ;
- missions assignées ;
- fichiers et livrables ;
- skills utilisés ;
- outils et permissions ;
- modèle IA ;
- journal des événements pertinents.

## 5. Siège virtuel
Le siège est une visualisation. Cliquer sur un département ouvre sa vue. Cliquer sur un agent ouvre sa fiche. Les animations représentent les états réels : disponible, travail, attente de validation, blocage, erreur.

Prévoir une vue alternative accessible sous forme de liste/tableau pour l'accessibilité, les petits écrans et les appareils peu puissants.

## 6. Principes UX
- Les actions importantes ont un libellé explicite.
- Les validations présentent les paramètres exacts de l'action.
- Les erreurs expliquent la cause et la prochaine étape.
- Les états temps réel ne doivent pas être confondus avec des animations décoratives.
- Mobile/tablette : privilégier dashboard et listes, réduire la 3D.
