# 04 — Agent Engine et workflows

## 1. Cycle d'une demande
1. Réception et enregistrement de la demande.
2. Analyse de l'intention et détection des informations manquantes.
3. Création d'un brief structuré.
4. Décomposition en tâches et dépendances.
5. Estimation des outils, skills, coûts et risques.
6. Vérification des politiques d'approbation.
7. Approbation du plan si nécessaire.
8. Délégation et exécution.
9. Contrôle qualité.
10. Consolidation des livrables.
11. Rapport et clôture.

## 2. Exemple
Demande : « Préparer une vidéo publicitaire pour un produit ».

Awa définit le public, l'objectif, le format et les contraintes. Elle propose un plan au CEO si des choix stratégiques ou dépenses sont concernés. Le responsable audiovisuel reçoit le brief, le répartit entre recherche, script, montage et motion design. Les agents sélectionnent les skills autorisés et exécutent les tâches. Les livrables sont vérifiés avant présentation.

## 3. Objets de workflow
- Workflow : processus global.
- Mission : unité de travail attribuée à un agent.
- Sous-tâche : étape atomique.
- Dépendance : condition préalable.
- Livrable : fichier ou résultat structuré.
- Approval : décision humaine attendue.
- Run : tentative d'exécution.
- Event : changement observable.

## 4. Statuts de mission
`draft`, `planned`, `awaiting_approval`, `queued`, `running`, `blocked`, `review`, `completed`, `failed`, `cancelled`.

Les transitions sont validées côté serveur. Une mission terminée ne peut être rouverte que par une action explicite et auditée.

## 5. Robustesse
- Chaque exécution possède un identifiant idempotent.
- Les retries sont limités et avec délai progressif.
- Les erreurs sont classées : transitoire, configuration, permission, validation, fatale.
- Une tâche longue enregistre sa progression.
- Les interruptions permettent une reprise sans dupliquer les effets.
- Les workflows ont une limite de profondeur de délégation et un budget global.

## 6. Planification
L'agent propose un plan JSON validé par schéma, pas uniquement du texte libre. Le backend vérifie les agents ciblés, les dépendances, les permissions et les budgets avant de créer les tâches.

## 7. Contrôle qualité
Chaque mission définit des critères d'acceptation. Le contrôle peut être effectué par un agent QA, un responsable, des tests automatisés ou une validation humaine. Un agent ne doit pas déclarer un livrable conforme sans preuve ou vérification documentée.
