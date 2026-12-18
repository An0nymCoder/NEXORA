# 07 — AI Gateway et mémoire

## 1. AI Gateway
Le backend appelle les modèles via une couche unique afin que les agents ne dépendent pas directement d'un fournisseur.

Responsabilités :
- adaptateurs par fournisseur ;
- catalogue des modèles disponibles ;
- sélection selon tâche, qualité, latence et coût ;
- normalisation des messages et réponses ;
- gestion des erreurs et limites ;
- comptabilisation tokens/coûts ;
- journalisation sans fuite de données ;
- fallback contrôlé.

## 2. Multi-fournisseurs
Prévoir plusieurs fournisseurs API. Le fournisseur principal, les modèles et les clés ne sont pas encore définitivement choisis. Les clés sont configurées côté serveur, jamais dans le navigateur. Un fournisseur local pourra être ajouté via le même contrat d'adaptateur.

## 3. Routage
Chaque agent peut avoir un modèle par défaut, mais le routage peut être remplacé par tâche. Exemples de critères :
- raisonnement complexe ;
- génération de code ;
- vision et analyse d'image ;
- coût ;
- vitesse ;
- disponibilité ;
- confidentialité et résidence des données.

Ne pas choisir un modèle uniquement sur son nom : effectuer des tests comparatifs sur des tâches représentatives de NEXORA.

## 4. Budgets
- plafond par mission ;
- plafond par agent et par période ;
- estimation avant exécution ;
- arrêt ou demande d'approbation en cas de dépassement ;
- suivi des appels, tokens et coûts.

## 5. Mémoire
Trois niveaux :
- Mémoire de mission : brief, décisions, tâches, fichiers et résultats.
- Mémoire d'agent : procédures et préférences opérationnelles autorisées.
- Mémoire organisationnelle : règles, projets, décisions validées et connaissances communes.

La base relationnelle garde les données structurées. Les embeddings servent à retrouver du contenu pertinent, pas à remplacer la source de vérité.

## 6. Règles de mémoire
- Conserver provenance, date, propriétaire et niveau de confiance.
- Séparer faits confirmés, hypothèses et suggestions.
- Ne pas enregistrer secrets ou données sensibles dans une mémoire vectorielle générique.
- Prévoir expiration, correction et suppression.
- Les agents ne partagent que les mémoires auxquelles ils ont accès.
