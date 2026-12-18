# 10 — Local Runtime et traitements multimédias

## 1. Rôle
Le Local Runtime est un worker installé sur la machine Ubuntu de l'utilisateur. Il permet au backend central de demander des traitements locaux autorisés lorsque la machine est en ligne.

Exemples potentiels : FFmpeg, scripts Python approuvés, traitements de fichiers, Blender en mode batch si installé et configuré.

## 2. Architecture de connexion
- Le worker initie une connexion sortante sécurisée.
- Authentification par identité de worker et jetons courts.
- Le serveur ne peut envoyer que des tâches inscrites dans une allowlist.
- Heartbeat et état de disponibilité.
- Files d'attente et accusés de réception.
- Isolation par répertoire de travail.
- Téléversement contrôlé des entrées et résultats.

Ne pas exposer directement un port local sur Internet.

## 3. Contrat d'exécution
Une tâche locale définit :
- `job_id` ;
- type de traitement ;
- version du runner ;
- arguments validés ;
- fichiers d'entrée autorisés ;
- limites CPU, mémoire, durée et taille ;
- permissions réseau ;
- chemin de sortie isolé.

## 4. Outils audiovisuels
- FFmpeg : conversion, découpage, extraction audio, assemblage.
- Blender : rendu ou traitement automatisé lorsque présent.
- After Effects : ne pas présumer de disponibilité sous Ubuntu ; son automatisation dépend d'une machine compatible et d'une installation/licence adaptées.
- Outils supplémentaires : ajouter un adaptateur après test réel.

## 5. Sécurité et fiabilité
- Aucun `eval` ou shell libre piloté par le modèle.
- Liste de commandes et paramètres autorisés.
- Répertoires temporaires isolés.
- Nettoyage automatique après délai.
- Vérification checksum et type de fichier.
- Limites de taille, durée et concurrence.
- Journal d'exécution et version des outils.
- Le système cloud continue à fonctionner lorsque le worker local est hors ligne.

## 6. Déploiement progressif
Commencer par un runner local minimal qui exécute une commande FFmpeg prédéfinie sur un fichier de test. Étendre ensuite aux autres tâches après validation de l'isolation et des permissions.
