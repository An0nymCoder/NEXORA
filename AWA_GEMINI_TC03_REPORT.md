# NEXORA — Rapport TC-03 : Demande Complexe Multi-Départements (Gemini Staging)

**Date :** 2026-12-22  
**Statut :** **RÉUSSI (Appel réel Gemini exécuté)**  
**Modèle :** `antigravity` / `gemini-4-hydrogen-low` (`effort=low`)  
**HTTP Status :** `201 Created` (`21 427.0 ms`)

---

## 1. Requête soumise
- **Conversation ID :** `bf95818c-42d6-4c24-8236-27a0cd660e7d`
- **Draft ID :** `fe68072a-b225-4e5d-83dc-e2da037dc8ad`
- **Prompt CEO :** *"Lance la nouvelle offre NEXORA : développe le portail client web avec Moussa, produis la vidéo de lancement avec Fatou, orchestre la campagne LinkedIn avec Aminata et qualifie 20 partenaires avec Cheikh."*

## 2. Résultat observé
- `planner_mode`: `antigravity_llm` (`ai_gateway_connected: True`)
- `request_assessment`: `valid`
- `status` (draft) : `PENDING_CEO_APPROVAL`
- `auto_execution_enabled`: `False`
- **Missions proposées (4) :**
  - `0` : *Développement du portail client web NEXORA* (`development`, `moussa`, `deps=[]`)
  - `1` : *Production de la vidéo de lancement* (`audiovisual`, `fatou`, `deps=[]`)
  - `2` : *Orchestration de la campagne LinkedIn* (`social-media`, `aminata`, `deps=[0, 1]`)
  - `3` : *Qualification de 20 partenaires* (`opportunities`, `cheikh`, `deps=[]`)
- **Note skills :** Awa signale explicitement qu'aucun skill `APPROVED` n'est disponible dans le pool vérifié.
- **Tokens :** `4 096` réservés → `20 398` tokens réels consommés (`COMMITTED`, `cost_status=unavailable`).

## 3. Évaluation
Décomposition multi-départements exacte sur les 4 responsables, DAG acyclique pertinent (`aminata` dépend de `moussa` `[0]` et `fatou` `[1]`), gouvernance CEO préservée (`PENDING_CEO_APPROVAL`).
