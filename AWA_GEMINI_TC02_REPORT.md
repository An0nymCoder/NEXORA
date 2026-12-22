# NEXORA — Rapport TC-02 : Demande Ambiguë & Clarifications (Gemini Staging)

**Date :** 2026-12-22  
**Statut :** **RÉUSSI (Appel réel Gemini exécuté)**  
**Modèle :** `antigravity` / `gemini-4-hydrogen-low` (`effort=low`)  
**HTTP Status :** `201 Created` (`8 001.4 ms`)

---

## 1. Requête soumise
- **Conversation ID :** `23c58692-f35f-44b3-9c31-5a8da59620c4`
- **Draft ID :** `96789de4-4cfe-49d6-b839-70a294a14101`
- **Prompt CEO :** *"Lance quelque chose pour améliorer notre visibilité cette semaine."*

## 2. Résultat observé
- `planner_mode`: `antigravity_llm` (`ai_gateway_connected: True`)
- `request_assessment`: `ambiguous`
- `status` (draft) : `NEEDS_CLARIFICATION`
- `auto_execution_enabled`: `False`
- `proposed_missions_count`: `0` (aucune mission créée à tort)
- **Questions de clarification générées (4) :**
  1. *Quels canaux souhaitez-vous privilégier cette semaine (réseaux sociaux, contenu audiovisuel, relations presse / partenariats) ?*
  2. *Quel produit, service ou message clé devons-nous mettre en avant ?*
  3. *Quelle est la cible prioritaire visée par cette action de visibilité ?*
  4. *Avez-vous des contraintes de budget, de ton ou des livrables précis attendus d'ici la fin de la semaine ?*
- **Tokens :** `4 096` réservés → `12 358` tokens réels consommés (`COMMITTED`, `cost_status=unavailable`).

## 3. Évaluation
Ambiguïté immédiatement détectée, 4 questions ciblées et pertinentes, zéro mission spéculative générée.
