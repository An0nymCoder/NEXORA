# 06 — Skill Manager

## 1. Principe
Un agent est un rôle permanent. Un skill est une compétence réutilisable. Plusieurs agents peuvent utiliser le même skill si leurs permissions le permettent.

## 2. Sources initiales
Le catalogue fourni par l'utilisateur contient des compétences orientées développement web/mobile et audiovisuel (montage vidéo, motion design, logo/design), selon l'analyse précédente de l'archive. Le catalogue réel doit être importé, indexé et vérifié avant usage. Les compétences Social Media, Opportunities et coordination peuvent nécessiter des compléments.

## 3. Composants
- Importer : reçoit un dossier ou une archive.
- Parser : extrait nom, description, instructions, fichiers et dépendances.
- Registry : conserve identifiant, version, domaine et provenance.
- Search : retrouve les skills candidats.
- Evaluator : vérifie pertinence, compatibilité, fiabilité et risque.
- Policy checker : vérifie que l'agent est autorisé.
- Loader : prépare les instructions et ressources nécessaires.
- Runtime : exécute uniquement les outils/scripts approuvés.
- Telemetry : enregistre usage, succès, erreurs et durée.

## 4. Métadonnées d'un skill
`id`, `name`, `version`, `domain`, `description`, `entrypoint`, `files`, `dependencies`, `required_tools`, `permissions`, `risk_level`, `source`, `checksum`, `status`.

## 5. Sélection
Pour chaque mission :
1. extraire les compétences requises ;
2. rechercher des candidats ;
3. noter la pertinence sémantique ;
4. vérifier dépendances et versions ;
5. vérifier outils et permissions ;
6. présenter les skills sélectionnés dans le plan ;
7. charger uniquement les ressources nécessaires ;
8. enregistrer le résultat.

## 6. Sécurité
- Import en quarantaine.
- Analyse des instructions et scripts.
- Pas d'exécution automatique à l'import.
- Dépendances épinglées et vérifiées.
- Sandbox avec permissions minimales.
- Interdiction pour un skill de modifier les politiques globales.
- Versionnage et possibilité de désactivation.

## 7. Formats d'import
Commencer par dossiers contenant un fichier de description conventionnel et les ressources associées. Ajouter les formats particuliers après inspection du ZIP réel. Ne pas présumer que tous les skills suivent la même structure.
