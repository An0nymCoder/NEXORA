# NEXORA — Phase 9 : Validation des 18 Spécialistes

**Date :** 2026-12-22  
**Statut :** Tous les 18 spécialistes disposent désormais d'une fiche YAML individuelle (`agents/<dept>/<slug>.yaml`), restent **`enabled: false`** / **`executable: false`**, et sont validés par `test_phase9_4_eighteen_specialist_yamls_and_db_consistency`.

---

## 1. Matrice de conformité des 18 spécialistes

| Slug | Nom | Département | Responsable | YAML créé | `enabled` / `executable` | Groupes skills recommandés | Statut |
|---|---|---|---|---|---|---|---|
| `software-analyst` | Software Analyst | `development` | `moussa` | `agents/development/software-analyst.yaml` | `false` / `false` | `Developpement-Web`, `skills-transverses` | **Conforme (Désactivé)** |
| `ui-ux-designer` | UI/UX Designer | `development` | `moussa` | `agents/development/ui-ux-designer.yaml` | `false` / `false` | `Developpement-Web`, `Design-Logo` | **Conforme (Désactivé)** |
| `software-developer` | Software Developer | `development` | `moussa` | `agents/development/software-developer.yaml` | `false` / `false` | `Developpement-Web`, `Developpement-Mobile` | **Conforme (Désactivé)** |
| `qa-engineer` | QA Engineer | `development` | `moussa` | `agents/development/qa-engineer.yaml` | `false` / `false` | `Developpement-Web`, `skills-transverses` | **Conforme (Désactivé)** |
| `creative-director` | Creative Director | `audiovisual` | `fatou` | `agents/audiovisual/creative-director.yaml` | `false` / `false` | `Motion-Design`, `Design-Logo` | **Conforme (Désactivé)** |
| `scriptwriter` | Scriptwriter | `audiovisual` | `fatou` | `agents/audiovisual/scriptwriter.yaml` | `false` / `false` | `Montage-Video`, `skills-transverses` | **Conforme (Désactivé)** |
| `video-researcher` | Video Researcher | `audiovisual` | `fatou` | `agents/audiovisual/video-researcher.yaml` | `false` / `false` | `Montage-Video`, `skills-transverses` | **Conforme (Désactivé)** |
| `video-editor` | Video Editor | `audiovisual` | `fatou` | `agents/audiovisual/video-editor.yaml` | `false` / `false` | `Montage-Video` | **Conforme (Désactivé)** |
| `motion-designer` | Motion Designer | `audiovisual` | `fatou` | `agents/audiovisual/motion-designer.yaml` | `false` / `false` | `Motion-Design` | **Conforme (Désactivé)** |
| `thumbnail-designer` | Thumbnail & Graphic Designer | `audiovisual` | `fatou` | `agents/audiovisual/thumbnail-designer.yaml` | `false` / `false` | `Design-Logo` | **Conforme (Désactivé)** |
| `social-strategist` | Social Media Strategist | `social-media` | `aminata` | `agents/social-media/social-strategist.yaml` | `false` / `false` | `skills-transverses` | **Conforme (Désactivé)** |
| `community-manager` | Community Manager | `social-media` | `aminata` | `agents/social-media/community-manager.yaml` | `false` / `false` | `skills-transverses` | **Conforme (Désactivé)** |
| `copywriter` | Content Strategist / Copywriter | `social-media` | `aminata` | `agents/social-media/copywriter.yaml` | `false` / `false` | `skills-transverses` | **Conforme (Désactivé)** |
| `social-analyst` | Social Media Analyst | `social-media` | `aminata` | `agents/social-media/social-analyst.yaml` | `false` / `false` | `skills-transverses` | **Conforme (Désactivé)** |
| `lead-researcher` | Lead Researcher | `opportunities` | `cheikh` | `agents/opportunities/lead-researcher.yaml` | `false` / `false` | `skills-transverses` | **Conforme (Désactivé)** |
| `business-analyst` | Business Analyst | `opportunities` | `cheikh` | `agents/opportunities/business-analyst.yaml` | `false` / `false` | `skills-transverses` | **Conforme (Désactivé)** |
| `linkedin-manager` | LinkedIn Manager | `opportunities` | `cheikh` | `agents/opportunities/linkedin-manager.yaml` | `false` / `false` | `skills-transverses` | **Conforme (Désactivé)** |
| `outreach-specialist` | Email & Outreach Specialist | `opportunities` | `cheikh` | `agents/opportunities/outreach-specialist.yaml` | `false` / `false` | `skills-transverses` | **Conforme (Désactivé)** |

*Réserve d'activation :* l'import, la vérification SHA-256 et l'approbation CEO de skills spécifiques en quarantaine devront être réalisés avant toute activation unitaire en Phase 2+.
