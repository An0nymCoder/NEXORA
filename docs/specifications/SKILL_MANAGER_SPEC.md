# Spécification du Skill Manager NEXORA

## 1. Sources autorisées et ressources externes

Les skills installés pour Antigravity dans `/home/an0nymcoder/Documents/Skills` constituent une **ressource externe** en lecture seule.

- **Sources autorisées pour import ultérieur (Phase 4)** :
  1. Le registre validé `/home/an0nymcoder/Documents/Skills/.agents/skills.json` (`77` skills `_agy` vérifiés : `63` métier dans `Skills/` + `14` transverses dans `.agents/skills-transverses/`).
  2. Les futurs skills internes créés spécifiquement pour NEXORA (notamment pour combler les besoins Social Media et Opportunities).
- **Sources strictement interdites à l'import automatique** :
  - `/home/an0nymcoder/Documents/Skills/.skill-hunter/` (dépôts bruts non filtrés, plus de 16 000 fichiers `SKILL.md` potentiellement non audités).
  - Les skills marqués `_ai` nécessitant des outils propriétaires absents (ex. `LogoDesign_ConceptionLogo_ai`), sauf adaptation manuelle explicite.

## 2. Règles d'import et cycle de vie

1. **Pas de copie massive automatique** : l'import est sélectif et piloté par la liste blanche (`skills/registry/allowlist.json`).
2. **Quarantaine** : tout skill entrant passe par l'état `quarantined` pour inspection avant activation (`active`).
3. **Intégrité et provenance** : calculer un checksum SHA-256 à l'import et conserver `SOURCES.json` (licence, dépôt source, score).
4. **Chargement progressif** : n'injecter dans le prompt d'un agent que le `SKILL.md` sélectionné ; charger `references/` ou `examples/` uniquement à la demande.

## 3. Métadonnées obligatoires (voir `skills/registry/schema.json`)

Chaque entrée du registre NEXORA doit comporter :
`id`, `name`, `version`, `domain`, `description`, `entrypoint`, `files`, `dependencies`, `required_tools`, `permissions`, `risk_level`, `source`, `checksum`, `status`.

*Note d'audit :* les `SKILL.md` externes actuels ne contiennent que `name` et `description` dans leur frontmatter YAML. Les champs `required_tools`, `permissions`, `risk_level` et `dependencies` devront être renseignés/validés lors de l'import en Phase 4.

## 4. Mécanismes de validation et permissions

- Un skill est **passif** (connaissances et procédures). Il ne peut jamais accorder de permission à un agent.
- Le Policy Checker vérifie avant chargement que :
  1. Le statut du skill est `active`.
  2. Le département/rôle de l'agent est habilité pour ce domaine.
  3. Tous les `required_tools` du skill sont présents dans les `allowed_tools` de l'agent.
- L'exécution de scripts éventuellement contenus dans un skill reste **désactivée par défaut** (`SKILLS_ALLOW_SCRIPT_EXECUTION=false`).

## 5. Risques liés aux instructions des skills

- **Injection de prompt indirecte** : les instructions d'un `SKILL.md` sont traitées comme des directives métier subordonnées aux règles système et politiques de sécurité de NEXORA.
- **Dépendance implicite à un autre harnais** : certains skills mentionnent des outils Antigravity ou Claude Code (`AskUserQuestion`, `run_command`, `swarm`, `mcp_*`). Le Loader devra filtrer ou mapper ces références vers les outils natifs de NEXORA.
- **Écart de couverture** : les départements *Social Media* et *Opportunities* nécessiteront la création ou l'ajout de skills ciblés en Phase 4+.
