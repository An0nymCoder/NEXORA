# Architecture du Skill Manager — Phase 4.2

## 1. Vue d'ensemble et gouvernance

Le **Skill Manager** centralise la découverte, la mise en quarantaine, l'analyse statique, le scoring explicable, l'approbation humaine CEO et la distribution isolée des skills pour NEXORA.

- **Source externe autorisée** : `/home/an0nymcoder/Documents/Skills` via le manifeste `.agents/skills.json` et la liste blanche [`skills/registry/allowlist.json`](../../skills/registry/allowlist.json) (**77 skills `_agy`**).
- **Exclusions impératives** : `.skill-hunter/**` et `**/*_ai/**`.
- **Aucune exécution automatique** : `SKILLS_ALLOW_SCRIPT_EXECUTION=false` est imposé ; tout `SKILL.md` est traité comme instruction non fiable jusqu'à validation CEO.

## 2. Modèles de données (migration `20261218_0005`)

- `skills` : fiche catalogue complète, chemins canoniques, empreinte `sha256_digest`, inventaire de fichiers, indicateurs de scripts, métadonnées déclarées, champs absents explicitement listés (`unknown_metadata_fields`), `static_analysis`, `score_total`, `score_breakdown`, statut et motif de revue.
- `skill_import_logs` : journal append-only des découvertes, importations, modifications SHA-256 détectées et rejets sécuritaires (`rejected_unlisted`, `rejected_traversal`, `rejected_symlink`, `rejected_malformed`).
- `skill_review_history` : traçabilité immuable de chaque transition avec `sha256_at_review` et `risk_level_at_review`.
- `mission_skill_selections` : association gouvernée entre une mission et les seuls skills `APPROVED` projetés dans son workspace isolé.

## 3. Workflow de validation et RBAC

États supportés (`apps/api/app/modules/skills/workflow.py`) :

```text
DISCOVERED -> QUARANTINED -> PENDING_REVIEW -> APPROVED | REJECTED | DISABLED
```

- `APPROVED -> DISABLED` rend immédiatement le skill indisponible pour toute nouvelle distribution.
- `DISABLED -> PENDING_REVIEW` permet la réactivation contrôlée nécessitant une nouvelle approbation CEO explicite.
- Toute modification SHA-256 détectée sur la source ou en quarantaine rétrograde automatiquement le skill vers `QUARANTINED` / `PENDING_REVIEW`.
- **RBAC** : `skill:approve` (approbation et rejet) est strictement réservé au rôle humain `ceo` ; les rôles `ai_agent` n'ont aucune permission.

## 4. Analyse statique & Classification des risques

`analyze_skill_static` (`apps/api/app/modules/skills/analyzer.py`) inspecte sans exécution :
- frontmatter YAML (`name`, `description`) et présence des champs absents ;
- scripts par extension (`.py`, `.sh`, `.ts`, `.js`, etc.) ;
- mentions de commandes CLI et d'URLs réseau ;
- signaux critiques : contournement des règles / prompt injection, exfiltration (`curl|sh`, netcat), commandes destructrices (`rm -rf`, `DROP DATABASE`), accès aux secrets (`~/.ssh`, `JWT_SECRET_KEY`), désactivation de protections (`--dangerously-skip-permissions`, `always-proceed`, `disable sandbox`), chemins externes au skill.

## 5. Scoring explicable (`/ 100`)

| Critère | Plage | Rôle |
|---|---|---|
| Domaine | `0–20` | Appartenance aux groupes validés |
| Utilité | `0–20` | Présence de sections structurées (`Purpose`, `Input`, `Output`, `Criteria`) |
| Qualité documentaire | `0–20` | Description, complétude et provenance `SOURCES.json` |
| Compatibilité | `0–15` | Suffixe `_agy` et départements cibles |
| Risque | `-35 à +15` | `+15` (`low`), `+8` (`medium`), `-15` (`high`), `-35` (`critical`) |
| Confiance | `0–10` | Provenance et absence de signaux d'injection/exfiltration |

> **Avertissement de sécurité** : un score élevé ne garantit jamais la sécurité ; l'approbation humaine du CEO reste obligatoire.

## 6. Distribution isolée aux missions

`SkillService.distribute_to_mission` :
1. Vérifie la permission `skill:distribute`.
2. Vérifie que chaque skill est au statut `APPROVED`.
3. Recalcule le SHA-256 de la copie en quarantaine et rejette en cas de divergence.
4. Projette uniquement les fichiers sélectionnés en lecture seule (`0444`) dans `<NEXORA_WORKSPACES_ROOT>/<mission_id>/.agents/skills/<slug>/`.
5. Émet `skill.distributed` via PostgreSQL + Redis Pub/Sub SSE et journalise dans `audit_logs` et `mission_logs`.
