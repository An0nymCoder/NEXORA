# NEXORA — Audit Global Final & État des Lieux

**Date :** 2026-12-22  
**Branche :** `main` (`aa2e40d`, aucun commit/push)

---

## 1. État des lieux par domaine

| Domaine | État | Détails clés |
|---|---|---|
| **Architecture Backend & Frontend** | **Terminé** | Monolithe modulaire FastAPI (`apps/api`) + Next.js 15 / React 19 (`apps/web`), sans microservices ni Temporal. |
| **Base de données & Migrations** | **Terminé** | 39 tables `20261220_0012 (head)`, `alembic check` sans dérive sur `nexora_test` et `nexora_staging` ; `nexora_dev` intacte en `20261219_0009`. |
| **AI Gateway & Budget** | **Durci & Validé** | `AiBudgetService` durci (enveloppe dynamique + `historical_max_tokens` + `estimated_tokens`) empêchant tout dépassement silencieux ; 3 appels réels Gemini validés (`TC-01..03`), `TC-04` bloqué `429`. |
| **Awa & Planification** | **Validé (réel partiel + simulé)** | `TC-01..03` validés sur `gemini-4-hydrogen-low` (`effort=low`) ; `TC-04..05` à exécuter après autorisation CEO. |
| **5 Responsables & 18 Spécialistes** | **Prêts / Verrouillés** | 5 responsables `is_enabled=True, is_executable=False` ; 18 spécialistes YAML + DB `is_enabled=False, is_executable=False`. |
| **Orchestration & Collaboration** | **Validé (simulé)** | DAG déterministe, vagues, messages, collaborations, livrables, supervision, `ResourceLock` (`409`). |
| **Execution Engine & Runtime** | **Validé (simulé) / Verrouillé** | `RuntimeManager`, `ProcessSupervisor`, `SandboxProfile` (cgroups/seccomp), `ANTIGRAVITY_RUNTIME_ENABLED=false`. |
| **Skill Manager** | **Validé (scripts bloqués)** | Allowlist, quarantaine, SHA-256, `SKILLS_ALLOW_SCRIPT_EXECUTION=False`. |
| **EventOutbox & Workers** | **Validé sur Staging** | `workers/outbox_worker.py` + `detect_stuck_entries()` (`28` événements publiés sur staging, `0` échec). |
| **Virtual Headquarters & UI** | **Validé** | 48 routes Next.js buildées, BFF vérifié sur staging, SSE `text/event-stream`, 3D/2D fallback. |
| **Sécurité & RBAC** | **Validé** | `401`/`403`, isolation multi-org, masquage secrets URL/logs, `AuditLog`. |
