# Sécurité et Gouvernance NEXORA

Ce document synthétise les garde-fous issus de `DocTechnique/05_GOUVERNANCE_ET_SECURITE.md` à appliquer dès la Phase 1.

## 1. Niveaux d'autonomie par type d'action

| Niveau | Nature de l'action | Règle d'autorisation |
|---|---|---|
| **0** | Lecture, recherche interne, analyse | Automatique selon périmètre agent |
| **1** | Rédaction de briefs, plans, brouillons | Automatique |
| **2** | Création/modification de fichiers dans un workspace dédié | Automatique dans le workspace de mission |
| **3** | Exécution d'outils allowlistés (cloud ou Local Runtime) | Autorisée avec quotas et journalisation |
| **4** | Action externe, financière, contractuelle, irréversible ou publique | **Approbation humaine CEO obligatoire** |

## 2. Actions soumises par défaut à approbation CEO

- Publication sur tout compte public (LinkedIn, X, Instagram, TikTok, YouTube, etc.).
- Envoi d'e-mails externes ou messages de prospection commerciale.
- Toute dépense, achat, abonnement ou engagement contractuel.
- Suppression définitive ou écrasement majeur de données/livrables.
- Partage de données sensibles ou confidentielles hors périmètre interne.
- Déploiement en production ou modification de secrets/permissions.

Une approbation est liée à une **action précise**, au **hash des paramètres** et à une **durée de validité**. Toute modification des paramètres invalide l'approbation.

## 3. Sécurité des secrets et de l'exécution

- **Zéro secret en clair dans le code ou Git** : clés API gérées côté serveur via variables protégées / gestionnaire de secrets.
- **Aucun shell libre pour le LLM** : pas de `shell=True`, pas d'`eval` ; uniquement des outils typés avec validation Pydantic et chemins confinés.
- **Protection anti-boucle et budgets** : profondeur max de délégation, nombre max d'étapes par run, plafond de coût et timeout par mission.
- **Journal d'audit immuable (`audit_logs`)** : acteur, mission, outil, paramètres expurgés, décision de politique, approbateur, résultat, modèle/tokens/coût.
