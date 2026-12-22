# NEXORA — Phase 10 : Préparation des Cinq Responsables

**Date :** 2026-12-22  
**Statut :** Tous `is_enabled=True`, **`is_executable=False`** (aucun responsable activé automatiquement).

---

## Matrice des cinq responsables (10.5)

| Slug | Nom | Département | Fiche & Instructions | Permissions & Limites | Communication & Supervision | Statut |
|---|---|---|---|---|---|---|
| `awa` | Awa | `management` | `agents/management/awa.yaml` | Max niveau 2 ; ne s'auto-approuve jamais | `/api/v1/messages`, `/api/v1/supervision/*` | **Prêt (non exécutable)** |
| `moussa` | Moussa | `development` | `agents/development/moussa.yaml` | Max niveau 3 ; aucun déploiement prod sans CEO | Briefs & livrables techniques | **Prêt (non exécutable)** |
| `fatou` | Fatou | `audiovisual` | `agents/audiovisual/fatou.yaml` | Max niveau 3 ; aucun achat/publication sans CEO | Collaborations & assets | **Prêt (non exécutable)** |
| `aminata` | Aminata | `social-media` | `agents/social-media/aminata.yaml` | Max niveau 2 ; aucune publication publique sans CEO | Campagnes & bilans | **Prêt (non exécutable)** |
| `cheikh` | Cheikh | `opportunities` | `agents/opportunities/cheikh.yaml` | Max niveau 2 ; aucun envoi prospection/devis sans CEO | Pipeline & veille | **Prêt (non exécutable)** |

**Activation individuelle & retour arrière :** passage unitaire à `is_executable=True` uniquement sur autorisation explicite du CEO (après validation d'Awa et du sandbox) ; désactivation immédiate via `PATCH /api/v1/agents/{id}` (`is_executable=False`).
