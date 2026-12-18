# 05 — Gouvernance et sécurité

## 1. Niveaux d'autonomie
- Niveau 0 — lecture et analyse.
- Niveau 1 — rédaction de propositions et plans.
- Niveau 2 — création/modification de fichiers dans un espace de travail dédié.
- Niveau 3 — exécution d'outils autorisés, avec limites et journalisation.
- Niveau 4 — action externe ou irréversible : approbation humaine obligatoire.

Le niveau est configuré par type d'action et non simplement par agent.

## 2. Approbation obligatoire par défaut
- publication sur un compte public ;
- envoi de messages externes ou prospection ;
- dépense, achat ou abonnement ;
- engagement contractuel ou commercial ;
- suppression définitive ou écrasement important ;
- partage de données sensibles ;
- déploiement en production ;
- action affectant les comptes, secrets ou permissions.

## 3. Matrice de permissions
Chaque outil définit :
- opérations permises ;
- rôles/agents autorisés ;
- ressources accessibles ;
- environnement autorisé ;
- besoin d'approbation ;
- limites de fréquence, taille, coût et durée.

Refus par défaut si une permission manque.

## 4. Sécurité des outils
- Aucun shell arbitraire accessible directement au modèle.
- Utiliser des outils typés et des commandes allowlistées.
- Valider les arguments côté serveur.
- Isoler les processus et limiter CPU, mémoire, disque et réseau.
- Scanner et limiter les fichiers entrants.
- Secrets stockés dans un gestionnaire de secrets ou variables protégées.
- Ne jamais écrire de clé API dans le frontend, les logs ou les prompts.
- Les URL et contenus externes sont considérés comme non fiables.

## 5. Sécurité des skills
Un skill est une source d'instructions potentiellement non fiable. Son contenu peut suggérer des actions, mais ne peut pas accorder des permissions. Les scripts nécessitent inspection, provenance, version, dépendances et exécution sandboxée.

## 6. Audit
Journaliser au minimum :
- qui ou quel agent a déclenché l'action ;
- mission et workflow associés ;
- outil et version utilisés ;
- paramètres expurgés des secrets ;
- décision d'autorisation ;
- approbateur et décision ;
- horodatage, résultat et erreur ;
- modèle, fournisseur, tokens et coût estimé si disponibles.

## 7. Approbations
Une approbation est liée à une action précise, une version des paramètres et une durée de validité. Toute modification des paramètres sensibles invalide l'approbation précédente.

## 8. Protection des données
Définir la durée de conservation, les droits d'accès, les sauvegardes et la suppression. Ne pas envoyer de données confidentielles à un fournisseur IA sans politique explicite. Prévoir export et suppression contrôlée des données utilisateur.
