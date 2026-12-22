# NEXORA — Phase 7 : Activation Contrôlée des Agents (5 Responsables & 18 Spécialistes)

**Statut actuel :**
- **5 responsables** : `is_enabled=True`, **`is_executable=False`** (état conservé).
- **18 spécialistes** : **`is_enabled=False`**, **`is_executable=False`** (désactivés et non exécutables).
- **Exécution réelle** : verrouillée (`ANTIGRAVITY_RUNTIME_ENABLED=false`, `ANTIGRAVITY_PLANNING_ENABLED=false`, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`, `auto_execution_enabled=False`).

---

## 1. Validation des 5 Responsables (7.5)

| Slug | Nom | Rôle exact (Source: `agents/roster.json` & YAML) | Département | Hiérarchie | `is_enabled` | `is_executable` | Statut Phase 7 |
|---|---|---|---|---|---|---|---|
| `awa` | Awa | Secrétaire Générale · Chief of Staff IA | `management` | `ceo` | `True` | `False` | **Prêt pour activation** (sous réserve Runtime OS) |
| `moussa` | Moussa | CTO · Development Lead | `development` | `awa` | `True` | `False` | **Prêt pour activation** (sous réserve Runtime OS) |
| `fatou` | Fatou | Head of Audiovisual Production | `audiovisual` | `awa` | `True` | `False` | **Prêt pour activation** (sous réserve Runtime OS) |
| `aminata` | Aminata | Head of Social Media | `social-media` | `awa` | `True` | `False` | **Prêt pour activation** (sous réserve Runtime OS) |
| `cheikh` | Cheikh | Head of Business Development | `opportunities` | `awa` | `True` | `False` | **Prêt pour activation** (sous réserve Runtime OS) |

*Note d'alignement documentaire :* Dans le cahier des charges Phase 7, les intitulés résumés mentionnaient Marketing/Admin/Recherche pour Fatou/Aminata/Cheikh ; la source de vérité du dépôt (`agents/roster.json` et `agents/*/*.yaml`) définit précisément Fatou en *Audiovisual Production*, Aminata en *Social Media*, et Cheikh en *Business Development / Opportunities*.

---

## 2. Validation des 18 Spécialistes (7.6)

Tous les 18 spécialistes sont présents dans `agents/roster.json` et en base PostgreSQL, avec `is_enabled=False` et `is_executable=False` :

- **Development (sous `moussa`)** : `software-analyst`, `ui-ux-designer`, `software-developer`, `qa-engineer`.
- **Audiovisual (sous `fatou`)** : `creative-director`, `scriptwriter`, `video-researcher`, `video-editor`, `motion-designer`, `thumbnail-designer`.
- **Social Media (sous `aminata`)** : `social-strategist`, `community-manager`, `copywriter`, `social-analyst`.
- **Opportunities (sous `cheikh`)** : `lead-researcher`, `business-analyst`, `linkedin-manager`, `outreach-specialist`.

### Analyse des compétences manquantes et doublons potentiels
- **Compétences manquantes** : aucun des 18 spécialistes ne dispose encore de fichier YAML individuel détaillé dans `agents/<dept>/` (seul `roster.json` et la base PostgreSQL portent leur définition de base), ni de skills `APPROVED` dédiés assignés par défaut.
- **Doublons / chevauchements potentiels à encadrer** :
  - `scriptwriter` (`audiovisual`) vs `copywriter` (`social-media`) : clarifier la frontière script vidéo vs texte éditorial/social.
  - `video-researcher` (`audiovisual`) vs `lead-researcher` (`opportunities`) : recherche documentaire/créative vs prospection B2B.
  - `software-analyst` (`development`) vs `business-analyst` (`opportunities`) : spécifications techniques vs analyse de marché/ROI.
- **Statut de tous les 18 spécialistes** : **Activation bloquée** (volontairement désactivés en Phase 7 ; activation unitaire conditionnée à la création de leur fiche YAML, l'assignation de skills `APPROVED`, la validation des tests fonctionnels/sécurité et l'autorisation explicite du CEO).

---

## 3. Procédure d'activation contrôlée future (après autorisation CEO)

1. **Prérequis infrastructure** : conteneurisation / cgroups / seccomp opérationnels ; migration `nexora_dev` à `20261220_0012` validée.
2. **Phase A (Planification Awa)** : activer `ANTIGRAVITY_PLANNING_ENABLED=true` avec budget mensuel strict (`AI_MONTHLY_BUDGET_USD` / `AI_MONTHLY_TOKEN_LIMIT`) et modèle `gemini-4-hydrogen-low` (`effort=low`).
3. **Phase B (Responsables)** : activer `is_executable=True` responsable par responsable (en commençant par `moussa` en mode sandbox strict) après smoke test validé.
4. **Phase C (Spécialistes)** : pour chaque spécialiste, créer le YAML dédié, associer uniquement des skills `APPROVED` vérifiés SHA-256, exécuter les tests fonctionnels et de sécurité, puis passer `is_enabled=True` puis `is_executable=True` sur décision CEO.
