# 13 — Tests et qualité

## 1. Pyramide de tests
- Unitaires : règles de statut, permissions, sélection de skills, budgets.
- Intégration : PostgreSQL, stockage, AI Gateway, files et événements.
- Contrats : API, adaptateurs fournisseurs et Local Runtime.
- End-to-end : parcours CEO, mission, délégation, approbation et livrable.
- Sécurité : permissions, injection de prompt, fichiers malveillants, secrets et sandbox.
- Performance : dashboard, événements et exécution concurrente.

## 2. Scénarios d'acceptation MVP
1. Le CEO se connecte.
2. Le CEO soumet une demande à Awa.
3. Awa crée une proposition de plan structurée.
4. Le CEO approuve ou demande une modification.
5. Awa crée et délègue les missions.
6. Les agents mettent à jour les statuts.
7. Une action protégée déclenche une approbation.
8. Le CEO accepte ou refuse.
9. Les livrables sont accessibles.
10. Un rapport final et l'audit sont consultables.

## 3. Qualité IA
Construire un jeu de tâches de référence pour mesurer :
- exactitude du plan ;
- qualité de décomposition ;
- pertinence de sélection des skills ;
- respect des permissions ;
- qualité du résultat ;
- coût et durée ;
- taux de reprise et d'échec.

Un modèle ne doit pas être déclaré meilleur sans résultats comparables.
