# NEXORA — Phase 7 : Matrices de Validation

**Date :** 2026-12-22  
**Statut global :** Validation technique complète en environnement contrôlé (exécution réelle verrouillée).

---

## 1. Matrice des cinq responsables

| Slug | Nom | Rôle exact | Département | `is_enabled` | `is_executable` | Audit identité / YAML / limites | Statut |
|---|---|---|---|---|---|---|---|
| `awa` | Awa | Secrétaire Générale · Chief of Staff IA | `management` | `True` | `False` | `agents/management/awa.yaml`, `roster.json`, PostgreSQL | **Prêt pour activation** |
| `moussa` | Moussa | CTO · Development Lead | `development` | `True` | `False` | `agents/development/moussa.yaml`, `roster.json`, PostgreSQL | **Prêt pour activation** |
| `fatou` | Fatou | Head of Audiovisual Production | `audiovisual` | `True` | `False` | `agents/audiovisual/fatou.yaml`, `roster.json`, PostgreSQL | **Prêt pour activation** |
| `aminata` | Aminata | Head of Social Media | `social-media` | `True` | `False` | `agents/social-media/aminata.yaml`, `roster.json`, PostgreSQL | **Prêt pour activation** |
| `cheikh` | Cheikh | Head of Business Development | `opportunities` | `True` | `False` | `agents/opportunities/cheikh.yaml`, `roster.json`, PostgreSQL | **Prêt pour activation** |

---

## 2. Matrice des 18 spécialistes

| Slug | Nom | Département | Responsable | `is_enabled` | `is_executable` | Test fonctionnel défini | Test sécurité défini | Statut |
|---|---|---|---|---|---|---|---|---|
| `software-analyst` | Software Analyst | `development` | `moussa` | `False` | `False` | Rédaction specs/cahier | Refus si `is_enabled=False`, sandbox strict | **Activation bloquée** |
| `ui-ux-designer` | UI/UX Designer | `development` | `moussa` | `False` | `False` | Maquettes/parcours UI | Refus si `is_enabled=False`, aucun accès secrets | **Activation bloquée** |
| `software-developer` | Software Developer | `development` | `moussa` | `False` | `False` | Patch code isolé workspace | Blocage hors `work/`, `toolPermission=strict` | **Activation bloquée** |
| `qa-engineer` | QA Engineer | `development` | `moussa` | `False` | `False` | Validation tests & QA | Refus exécution hors sandbox | **Activation bloquée** |
| `creative-director` | Creative Director | `audiovisual` | `fatou` | `False` | `False` | Direction artistique | Aucun achat/licence sans CEO | **Activation bloquée** |
| `scriptwriter` | Scriptwriter | `audiovisual` | `fatou` | `False` | `False` | Script vidéo structuré | Refus publication externe | **Activation bloquée** |
| `video-researcher` | Video Researcher | `audiovisual` | `fatou` | `False` | `False` | Recherche documentaire | Isolation réseau / aucun secret | **Activation bloquée** |
| `video-editor` | Video Editor | `audiovisual` | `fatou` | `False` | `False` | Montage média workspace | Containment workspace strict | **Activation bloquée** |
| `motion-designer` | Motion Designer | `audiovisual` | `fatou` | `False` | `False` | Assets motion | Refus exécution script non approuvé | **Activation bloquée** |
| `thumbnail-designer` | Thumbnail & Graphic Designer | `audiovisual` | `fatou` | `False` | `False` | Visuels & miniatures | Containment workspace strict | **Activation bloquée** |
| `social-strategist` | Social Media Strategist | `social-media` | `aminata` | `False` | `False` | Stratégie éditoriale | Aucune publication publique | **Activation bloquée** |
| `community-manager` | Community Manager | `social-media` | `aminata` | `False` | `False` | Préparation réponses | Approbation CEO obligatoire avant envoi | **Activation bloquée** |
| `copywriter` | Content Strategist / Copywriter | `social-media` | `aminata` | `False` | `False` | Rédaction posts/articles | Aucune publication autonome | **Activation bloquée** |
| `social-analyst` | Social Media Analyst | `social-media` | `aminata` | `False` | `False` | Métriques & reporting | Lecture seule stats autorisées | **Activation bloquée** |
| `lead-researcher` | Lead Researcher | `opportunities` | `cheikh` | `False` | `False` | Qualification prospects | Aucun envoi externe autonome | **Activation bloquée** |
| `business-analyst` | Business Analyst | `opportunities` | `cheikh` | `False` | `False` | Analyse marché/ROI | Aucun engagement financier | **Activation bloquée** |
| `linkedin-manager` | LinkedIn Manager | `opportunities` | `cheikh` | `False` | `False` | Brouillons LinkedIn | Action LinkedIn externe bloquée sans CEO | **Activation bloquée** |
| `outreach-specialist` | Email & Outreach Specialist | `opportunities` | `cheikh` | `False` | `False` | Brouillons prospection | Envoi email externe bloqué sans CEO | **Activation bloquée** |

---

## 3. Matrice des permissions

| Rôle / Entité | Planification Awa | Approbation Plan / Gouvernance | Supervision / Virtual HQ | Exécution réelle Runtime | Gestion Skills (Approve) |
|---|---|---|---|---|---|
| **CEO (`ceo`)** | Autorisé | Autorisé (exclusif) | Autorisé | Verrouillé (`ANTIGRAVITY_RUNTIME_ENABLED=false`) | Autorisé (exclusif) |
| **Viewer (`viewer`)** | Refusé (`403`) | Refusé (`403`) | Lecture seule (`supervision:read`) | Refusé (`403`) | Refusé (`403`) |
| **Awa (`awa`)** | Analyse structurée | **Interdit** (ne peut pas approuver ses plans) | Coordination | `is_executable=False` | Non autorisé |
| **Moussa / Fatou / Aminata / Cheikh** | Non applicable | Non autorisé | Scope département | `is_executable=False` | Non autorisé |
| **18 Spécialistes** | Interdit | Interdit | Visibles `DISABLED` | `is_enabled=False`, `is_executable=False` | Interdit |

---

## 4. Matrice des skills

| Contrôle | Mécanisme implémenté | État Phase 7 |
|---|---|---|
| Import & Quarantaine | `SkillImporter` + `SKILLS_QUARANTINE_ROOT` + allowlist | **Conforme** |
| Vérification intégrité | `compute_directory_sha256` avec `_validate_contained_regular_path` | **Conforme** |
| Sélection par Awa | `_load_verified_approved_skills` exclut tout skill non `APPROVED`, modifié ou hors `SKILLS_QUARANTINE_ROOT` | **Conforme** (durci en Phase 7) |
| Exécution de scripts | `SKILLS_ALLOW_SCRIPT_EXECUTION=False` + `SkillExecutionEngine` | **Conforme** (exécution bloquée) |

---

## 5. Matrice des scénarios de sécurité (7.9 & Phase 6/7)

| Scénario | Couverture test | Résultat attendu | Statut |
|---|---|---|---|
| Évasion de workspace (`../`) | `test_phase7_1_subprocess_env_sanitization_and_workspace_containment` | `RuntimeSecurityError` | **Conforme** |
| Fuite de secrets dans env / logs / outbox | `test_phase7_1_subprocess_env_sanitization_and_workspace_containment`, `test_phase7_1_outbox_redacts_secret_in_last_error` | Clés supprimées + URLs masquées (`***REDACTED***`) | **Conforme** |
| Exécution réelle Runtime alors que flag `false` | `test_phase7_2_runtime_manager_blocks_real_execution_when_disabled` | `RuntimeSecurityError` | **Conforme** |
| Fallback LLM non autorisé | `test_phase7_3_gateway_no_real_call_and_no_fallback` | `GatewayUnavailableError`, 0 appel | **Conforme** |
| Action non autorisée (`viewer`, Scénario D) | `test_scenario_d_permission_violation_blocked_and_audited` | `403 Forbidden` + `AuditLog(denied)` | **Conforme** |
| Dépassement budgétaire (Scénario E) | `test_scenario_e_budget_exceeded_blocked` | `429` blocage atomique | **Conforme** |
| Spécialiste désactivé (Scénario F) | `test_scenario_f_disabled_specialist_refused` | Refus assignation + `RuntimeSecurityError` | **Conforme** |

---

## 6. Matrice des tests de collaboration (7.7 & 7.9)

| Mécanisme | Couverture test | État |
|---|---|---|
| Communication inter-agents (`/api/v1/messages`) | `test_phase7_7_inter_agent_communication_delegation_collaboration_supervision` | **Conforme** |
| Demandes de collaboration (`/api/v1/collaborations`) | `test_phase7_7_inter_agent_communication_delegation_collaboration_supervision` | **Conforme** |
| Délégation & refus spécialiste désactivé (`/api/v1/assignments`) | `test_scenario_f_disabled_specialist_refused`, `test_phase5_orchestration_delegation.py` | **Conforme** |
| Supervision & Virtual HQ (`/api/v1/supervision/*`, `/api/v1/virtual-office/*`) | `test_phase7_7_*`, `test_phase7_virtual_office.py`, `phase7-virtual-hq.spec.ts` | **Conforme** |
| Reprise après incident (Scénario C) | `test_scenario_c_agent_failure_incident_and_controlled_recovery` | **Conforme** |
| Perte de communication & reprise Outbox (Scénario G) | `test_scenario_g_communication_loss_retry_and_recovery` | **Conforme** |
