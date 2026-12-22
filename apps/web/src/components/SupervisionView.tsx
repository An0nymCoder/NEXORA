"use client";

import {
  Activity,
  AlertTriangle,
  Bell,
  CheckCircle2,
  Coins,
  GitBranch,
  RefreshCw,
  UserCheck,
  Users,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  AssignmentListResponse,
  EventEnvelope,
  MissionListResponse,
  OrchestrationDetail,
  OrchestrationListResponse,
  SupervisionAgentsResponse,
  SupervisionOverview,
} from "@/lib/types";

interface SupervisionViewProps {
  userEmail: string;
}

const STATUS_BADGE: Record<string, string> = {
  READY: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  ACTIVE: "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan",
  ASSIGNED: "border-nexora-cyan/40 bg-nexora-cyan/10 text-nexora-cyan",
  BLOCKED: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  PENDING_ASSIGNMENT: "border-nexora-amber/40 bg-nexora-amber/10 text-nexora-amber",
  AWAITING_APPROVAL: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  COMPLETED: "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald",
  CANCELLED: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
  IN_PROGRESS: "border-nexora-violet/50 bg-nexora-violet/10 text-nexora-violet",
  FAILED: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
};

const STATUS_LABEL: Record<string, string> = {
  READY: "Prête",
  ACTIVE: "Active",
  ASSIGNED: "Attribuée",
  BLOCKED: "Bloquée",
  PENDING_ASSIGNMENT: "À attribuer",
  AWAITING_APPROVAL: "Validation CEO",
  COMPLETED: "Terminée",
  CANCELLED: "Annulée",
  IN_PROGRESS: "En cours",
  FAILED: "Échouée",
};

const MISSION_STATUS_LABEL: Record<string, string> = {
  draft: "Brouillon",
  planned: "Planifiée",
  awaiting_approval: "Validation CEO",
  queued: "En file",
  running: "En cours",
  blocked: "Bloquée",
  review: "En revue",
  completed: "Terminée",
  failed: "Échouée",
  cancelled: "Annulée",
};

const EVENT_LABELS: Partial<Record<EventEnvelope["type"], string>> = {
  "orchestration.created": "Orchestration initialisée",
  "orchestration.updated": "Orchestration mise à jour",
  "task.assigned": "Tâche attribuée",
  "task.reassigned": "Tâche réattribuée",
  "task.ready": "Tâche prête",
  "task.blocked": "Tâche bloquée",
  "collaboration.requested": "Collaboration demandée",
  "collaboration.accepted": "Collaboration acceptée",
  "collaboration.rejected": "Collaboration refusée",
  "agent.message.created": "Message inter-équipes",
  "workflow.created": "Workflow créé",
  "workflow.transitioned": "Transition de workflow",
  "workflow.blocked": "Workflow bloqué",
  "governance.approval_required": "Approbation CEO requise",
  "governance.approved": "Décision CEO approuvée",
  "governance.rejected": "Décision CEO refusée",
  "mission.created": "Mission créée",
  "mission.updated": "Mission mise à jour",
  "mission.status_changed": "Statut de mission modifié",
  "mission.cancelled": "Mission annulée",
  "mission.delegated": "Mission déléguée",
  "mission.report_generated": "Rapport généré",
  "awa.plan_created": "Plan Awa créé",
  "awa.draft_approved": "Brouillon Awa approuvé",
  "awa.draft_rejected": "Brouillon Awa refusé",
  "organization.updated": "Organisation mise à jour",
  "department.updated": "Département mis à jour",
  "agent.updated": "Agent mis à jour",
  "agent.status_changed": "Statut d'agent modifié",
  "audit.created": "Trace d'audit créée",
  "system.health_changed": "État système modifié",
};

const CRITICAL_EVENTS = new Set<EventEnvelope["type"]>([
  "governance.approval_required",
  "governance.rejected",
  "collaboration.rejected",
  "task.blocked",
  "workflow.blocked",
  "mission.cancelled",
  "runtime.error",
  "runtime.permission_required",
  "awa.draft_rejected",
]);

const POSITIVE_EVENTS = new Set<EventEnvelope["type"]>([
  "governance.approved",
  "collaboration.accepted",
  "task.ready",
  "awa.draft_approved",
]);

function eventToneClass(type: EventEnvelope["type"]): string {
  if (CRITICAL_EVENTS.has(type)) {
    return "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink";
  }
  if (POSITIVE_EVENTS.has(type)) {
    return "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald";
  }
  return "border-nexora-cyan/40 bg-nexora-cyan/10 text-nexora-cyan";
}

function eventCardBorder(type: EventEnvelope["type"]): string {
  if (CRITICAL_EVENTS.has(type)) {
    return "border-nexora-pink/40 bg-nexora-pink/5";
  }
  if (POSITIVE_EVENTS.has(type)) {
    return "border-nexora-emerald/30 bg-nexora-bg/60";
  }
  return "border-nexora-border bg-nexora-bg/60";
}

function formatEventTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("fr-FR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(date);
}

function extractEventActor(event: EventEnvelope): string | null {
  const p = event.payload ?? {};
  const agent =
    (typeof p.agent_slug === "string" && p.agent_slug) ||
    (typeof p.sender_agent_slug === "string" && p.sender_agent_slug) ||
    (typeof p.requester_agent_slug === "string" && p.requester_agent_slug) ||
    (typeof p.sender === "string" && p.sender) ||
    null;
  if (agent) return agent;
  if (event.actor_id) return `acteur:${event.actor_id.slice(0, 8)}`;
  return null;
}

function extractEventMission(event: EventEnvelope): string | null {
  const p = event.payload ?? {};
  const missionId =
    (typeof p.mission_id === "string" && p.mission_id) ||
    (event.aggregate_type === "mission" ? event.aggregate_id : null);
  const title = typeof p.title === "string" && p.title.trim() ? p.title.trim() : null;
  if (title && missionId) return `${title} (${missionId.slice(0, 8)})`;
  if (title) return title;
  if (missionId) return missionId.slice(0, 8);
  return null;
}

export function SupervisionView({ userEmail }: SupervisionViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [overview, setOverview] = useState<SupervisionOverview | null>(null);
  const [agents, setAgents] = useState<SupervisionAgentsResponse | null>(null);
  const [orchestrations, setOrchestrations] = useState<OrchestrationListResponse | null>(null);
  const [assignments, setAssignments] = useState<AssignmentListResponse | null>(null);
  const [missions, setMissions] = useState<MissionListResponse | null>(null);
  const [detail, setDetail] = useState<OrchestrationDetail | null>(null);
  const [selectedOrchId, setSelectedOrchId] = useState<string | null>(null);

  const [orchMissionId, setOrchMissionId] = useState("");
  const [assignMissionId, setAssignMissionId] = useState("");
  const [assignAgentSlug, setAssignAgentSlug] = useState("");
  const [assignReason, setAssignReason] = useState("");
  const [ceoApproved, setCeoApproved] = useState(false);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handleAuthError = useCallback((err: unknown, fallback: string) => {
    if (err instanceof ApiError && err.status === 401) {
      routerRef.current.push("/login");
      routerRef.current.refresh();
      return;
    }
    setError(err instanceof ApiError ? err.message : fallback);
  }, []);

  const loadAll = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const [ov, ag, orch, assigns, missionList] = await Promise.all([
          apiRequest<SupervisionOverview>("/api/supervision/overview"),
          apiRequest<SupervisionAgentsResponse>("/api/supervision/agents"),
          apiRequest<OrchestrationListResponse>("/api/orchestrations"),
          apiRequest<AssignmentListResponse>("/api/assignments"),
          apiRequest<MissionListResponse>("/api/missions"),
        ]);
        setOverview(ov);
        setAgents(ag);
        setOrchestrations(orch);
        setAssignments(assigns);
        setMissions(missionList);
        setOrchMissionId((current) => current || missionList.items[0]?.id || "");
        setAssignMissionId((current) => current || missionList.items[0]?.id || "");
        setAssignAgentSlug((current) => current || ag.active_leads[0]?.slug || "");
      } catch (err) {
        handleAuthError(err, "Impossible de charger la supervision.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [handleAuthError],
  );

  useEffect(() => {
    void loadAll(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadAll]);

  const loadDetail = useCallback(
    async (orchestrationId: string) => {
      try {
        const res = await apiRequest<OrchestrationDetail>(
          `/api/orchestrations/${orchestrationId}`,
        );
        setDetail(res);
        setSelectedOrchId(orchestrationId);
      } catch (err) {
        handleAuthError(err, "Impossible de charger l'orchestration.");
      }
    },
    [handleAuthError],
  );

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type.startsWith("orchestration.") ||
        event.type.startsWith("task.") ||
        event.type.startsWith("workflow.") ||
        event.type.startsWith("governance.") ||
        event.type.startsWith("collaboration.") ||
        event.type === "agent.message.created" ||
        event.type === "mission.created" ||
        event.type === "mission.status_changed" ||
        event.type === "mission.cancelled"
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadAll(true);
          if (selectedOrchId) {
            void loadDetail(selectedOrchId);
          }
        }, 300);
      }
    },
    [loadAll, loadDetail, selectedOrchId],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function handleCreateOrchestration(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!orchMissionId) {
      setError("Sélectionnez une mission approuvée à orchestrer.");
      return;
    }
    setBusy(true);
    try {
      const created = await apiRequest<OrchestrationDetail>("/api/orchestrations", {
        method: "POST",
        body: { mission_id: orchMissionId, strategy: "dependency_wave" },
      });
      setDetail(created);
      setSelectedOrchId(created.id);
      setNotice(
        created.idempotent_replay
          ? `Orchestration existante restituée (${created.task_count} tâche(s), statut ${STATUS_LABEL[created.status] ?? created.status}).`
          : `Orchestration préparée : ${created.task_count} tâche(s), statut ${STATUS_LABEL[created.status] ?? created.status}.`,
      );
      await loadAll(true);
    } catch (err) {
      handleAuthError(err, "Initialisation d'orchestration impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRecompute(orchestrationId: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<OrchestrationDetail>(
        `/api/orchestrations/${orchestrationId}/recompute`,
        { method: "POST" },
      );
      setDetail(updated);
      setSelectedOrchId(updated.id);
      setNotice(
        `Recalcul effectué : statut ${STATUS_LABEL[updated.status] ?? updated.status}.`,
      );
      await loadAll(true);
    } catch (err) {
      handleAuthError(err, "Recalcul impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAssign(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!assignMissionId || !assignAgentSlug) {
      setError("Sélectionnez une mission et un responsable.");
      return;
    }
    setBusy(true);
    try {
      const assignment = await apiRequest<AssignmentListResponse["items"][number]>(
        "/api/assignments",
        {
          method: "POST",
          body: {
            mission_id: assignMissionId,
            agent_slug: assignAgentSlug,
            reason: assignReason.trim() || "Attribution depuis la supervision CEO.",
            ceo_approved: ceoApproved,
          },
        },
      );
      setNotice(
        `Mission attribuée à ${assignment.agent_name} — statut ${STATUS_LABEL[assignment.status] ?? assignment.status}.`,
      );
      setAssignReason("");
      setCeoApproved(false);
      await loadAll(true);
    } catch (err) {
      handleAuthError(err, "Attribution impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelAssignment(assignmentId: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const cancelled = await apiRequest<AssignmentListResponse["items"][number]>(
        `/api/assignments/${assignmentId}/cancel`,
        {
          method: "POST",
          body: { reason: "Annulation demandée depuis la supervision CEO." },
        },
      );
      setNotice(`Attribution de ${cancelled.agent_name} annulée (historique conservé).`);
      await loadAll(true);
    } catch (err) {
      handleAuthError(err, "Annulation d'attribution impossible.");
    } finally {
      setBusy(false);
    }
  }

  const activeAssignments = assignments?.items.filter((a) => a.status === "ACTIVE") ?? [];
  const leads = agents?.active_leads ?? [];
  const visibleRecentEvents = (overview?.recent_events ?? []).filter(
    (ev) => !ev.organization_id || !overview?.organization_id || ev.organization_id === overview.organization_id,
  );
  const spent = overview?.budget_spent_usd ?? 0;
  const limit = overview?.budget_limit_usd ?? 0;
  const budgetPct = limit > 0 ? Math.min(100, Math.round((spent / limit) * 100)) : null;

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Supervision &amp; Orchestration
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Activity className="h-5 w-5 text-nexora-cyan" />
              Supervision opérationnelle
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Vue consolidée des orchestrations, attributions et événements en direct. Les tâches sont préparées avant toute exécution contrôlée.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadAll(false)}
            disabled={loading || busy}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted hover:text-white disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Actualiser
          </button>
        </div>

        {error ? (
          <div
            role="alert"
            className="rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-4 py-3 text-sm text-nexora-pink"
          >
            {error}
          </div>
        ) : null}
        {notice ? (
          <div
            role="status"
            className="rounded-xl border border-nexora-emerald/40 bg-nexora-emerald/10 px-4 py-3 text-sm text-nexora-emerald"
          >
            {notice}
          </div>
        ) : null}

        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {[
            {
              label: "Missions suivies",
              value: String(overview?.missions_total ?? 0),
              tone: "text-white",
            },
            {
              label: "Orchestrations",
              value: String(overview?.orchestrations_total ?? 0),
              tone: "text-nexora-cyan",
            },
            {
              label: "Tâches prêtes",
              value: String(overview?.missions_ready_for_execution ?? 0),
              tone: "text-nexora-emerald",
            },
            {
              label: "Approbations en attente",
              value: String(overview?.pending_governance_requests ?? 0),
              tone: "text-nexora-amber",
            },
          ].map((kpi) => (
            <div key={kpi.label} className="nexora-panel rounded-2xl p-4">
              <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                {kpi.label}
              </p>
              <p className={`mt-1 text-2xl font-semibold ${kpi.tone}`}>{kpi.value}</p>
            </div>
          ))}

          <div className="nexora-panel rounded-2xl p-4">
            <p className="flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              <Coins className="h-3.5 w-3.5 text-nexora-emerald" />
              Budget IA
            </p>
            <p className="mt-1 font-mono text-xl font-semibold text-nexora-emerald">
              ${spent.toFixed(2)}
              {limit > 0 ? (
                <span className="text-xs font-normal text-nexora-muted">
                  {" "}
                  / ${limit.toFixed(2)}
                </span>
              ) : null}
            </p>
            {budgetPct !== null ? (
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-nexora-bg">
                <div
                  className={`h-full rounded-full ${
                    budgetPct > 85 ? "bg-nexora-pink" : budgetPct > 60 ? "bg-nexora-amber" : "bg-nexora-emerald"
                  }`}
                  style={{ width: `${budgetPct}%` }}
                />
              </div>
            ) : (
              <p className="mt-1 font-mono text-[10px] text-nexora-muted">Plafond non défini</p>
            )}
          </div>
        </section>

        <section className="nexora-panel flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${
                overview?.phase6_execution_locked !== false
                  ? "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber"
                  : "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald"
              }`}
            >
              {overview?.phase6_execution_locked !== false
                ? "Exécution réelle verrouillée"
                : "Exécution autorisée"}
            </span>
            <span className="text-nexora-muted">
              En attente d&apos;autorisation :{" "}
              <strong className="text-white">
                {overview?.missions_awaiting_execution_auth ?? 0}
              </strong>
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-4 font-mono text-[11px] text-nexora-muted">
            <span>
              Sessions actives :{" "}
              <strong className="text-nexora-cyan">{overview?.runtime_sessions_active ?? 0}</strong>
            </span>
            <span>
              Notifications en file :{" "}
              <strong className="text-white">{overview?.outbox_pending_count ?? 0}</strong> en attente /{" "}
              <strong className="text-nexora-pink">{overview?.outbox_failed_count ?? 0}</strong> échec(s)
            </span>
          </div>
        </section>

        <section className="grid gap-6 lg:grid-cols-[1.1fr_1fr]">
          <div className="nexora-panel space-y-3 rounded-2xl p-4">
            <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <GitBranch className="h-3.5 w-3.5 text-nexora-cyan" />
              Orchestrations ({orchestrations?.total ?? 0})
            </h2>

            <form
              onSubmit={handleCreateOrchestration}
              className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3"
            >
              <p className="font-mono text-[11px] uppercase text-nexora-cyan">
                Initialiser une orchestration (préparation)
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <select
                  aria-label="Mission à orchestrer"
                  value={orchMissionId}
                  onChange={(e) => setOrchMissionId(e.target.value)}
                  className="min-w-[220px] flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <option value="">Sélectionner une mission</option>
                  {(missions?.items ?? []).map((mission) => (
                    <option key={mission.id} value={mission.id}>
                      {mission.title} ({MISSION_STATUS_LABEL[mission.status] ?? mission.status})
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={busy || !orchMissionId}
                  className="rounded-lg border border-nexora-violet bg-nexora-violet/20 px-3 py-1.5 font-mono text-xs text-white hover:bg-nexora-violet/35 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  Orchestrer
                </button>
              </div>
            </form>

            {loading && !orchestrations ? (
              <p className="py-8 text-center text-sm text-nexora-muted">Chargement...</p>
            ) : !orchestrations || orchestrations.items.length === 0 ? (
              <p className="py-8 text-center text-sm text-nexora-muted">
                Aucune orchestration préparée.
              </p>
            ) : (
              <div className="max-h-[340px] space-y-2 overflow-y-auto pr-1">
                {orchestrations.items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => void loadDetail(item.id)}
                    className={`w-full rounded-xl border p-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                      selectedOrchId === item.id
                        ? "border-nexora-cyan bg-nexora-panelSoft"
                        : "border-nexora-border bg-nexora-bg/60 hover:border-nexora-violet/50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-white">
                        {item.mission_title}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          STATUS_BADGE[item.status] ?? STATUS_BADGE.ACTIVE
                        }`}
                      >
                        {STATUS_LABEL[item.status] ?? item.status}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                      {item.task_count} tâche(s) · {item.ready_count} prête(s) ·{" "}
                      {item.blocked_count} bloquée(s)
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="nexora-panel space-y-3 rounded-2xl p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Détail &amp; vagues d&apos;exécution
              </h2>
              {detail ? (
                <button
                  type="button"
                  onClick={() => void handleRecompute(detail.id)}
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-nexora-border px-2.5 py-1 font-mono text-[11px] text-nexora-cyan hover:border-nexora-cyan/60 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <RefreshCw className="h-3 w-3" />
                  Recalculer
                </button>
              ) : null}
            </div>
            {!detail ? (
              <p className="py-12 text-center text-sm text-nexora-muted">
                Sélectionnez une orchestration pour inspecter ses vagues, dépendances et tâches préparées.
              </p>
            ) : (
              <>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-white">{detail.mission_title}</span>
                    <span
                      className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                        STATUS_BADGE[detail.status] ?? STATUS_BADGE.ACTIVE
                      }`}
                    >
                      {STATUS_LABEL[detail.status] ?? detail.status}
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                    Tâches : {detail.task_count} · Prêtes : {detail.ready_count} · Bloquées :{" "}
                    {detail.blocked_count} · À attribuer : {detail.pending_assignment_count}
                  </p>
                </div>
                <div className="max-h-[360px] space-y-2 overflow-y-auto pr-1">
                  {[...detail.tasks]
                    .sort((a, b) => a.wave - b.wave || a.mission_title.localeCompare(b.mission_title))
                    .map((task) => (
                      <div
                        key={task.id}
                        className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-white">{task.mission_title}</span>
                          <div className="flex items-center gap-1.5">
                            <span className="rounded-full border border-nexora-violet/40 bg-nexora-violet/10 px-2 py-0.5 font-mono text-[10px] text-nexora-violet">
                              Vague {task.wave}
                              {task.is_parallel ? " · parallèle" : ""}
                            </span>
                            <span
                              className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                                STATUS_BADGE[task.status] ?? STATUS_BADGE.ACTIVE
                              }`}
                            >
                              {STATUS_LABEL[task.status] ?? task.status}
                            </span>
                          </div>
                        </div>
                        <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                          Responsable : {task.assigned_agent_name ?? task.assigned_agent_slug ?? "non attribué"} · Mission :{" "}
                          {MISSION_STATUS_LABEL[task.mission_status] ?? task.mission_status}
                        </p>
                        {task.blocked_reason ? (
                          <p className="mt-1 flex items-center gap-1 text-[10px] text-nexora-amber">
                            <AlertTriangle className="h-3 w-3" />
                            {task.blocked_reason}
                          </p>
                        ) : null}
                      </div>
                    ))}
                </div>
              </>
            )}
          </div>
        </section>

        <section className="grid gap-6 lg:grid-cols-[1fr_1fr]">
          <div className="nexora-panel space-y-3 rounded-2xl p-4">
            <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <Users className="h-3.5 w-3.5 text-nexora-emerald" />
              Délégation contrôlée ({activeAssignments.length} active(s))
            </h2>
            <form
              onSubmit={handleAssign}
              className="grid gap-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3"
            >
              <select
                aria-label="Mission à attribuer"
                value={assignMissionId}
                onChange={(e) => setAssignMissionId(e.target.value)}
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <option value="">Sélectionner une mission</option>
                {(missions?.items ?? []).map((mission) => (
                  <option key={mission.id} value={mission.id}>
                    {mission.title} ({mission.assigned_agent_name})
                  </option>
                ))}
              </select>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Agent responsable"
                  value={assignAgentSlug}
                  onChange={(e) => setAssignAgentSlug(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  {leads.length === 0 ? (
                    <option value="">Aucun responsable disponible</option>
                  ) : (
                    leads.map((lead) => (
                      <option key={lead.id} value={lead.slug}>
                        {lead.display_name} ({lead.department_name})
                      </option>
                    ))
                  )}
                </select>
                <input
                  aria-label="Raison de l'attribution"
                  value={assignReason}
                  onChange={(e) => setAssignReason(e.target.value)}
                  placeholder="Motif de l'attribution (optionnel)"
                  className="min-w-[180px] flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>
              <label className="flex items-center gap-2 text-[11px] text-nexora-muted">
                <input
                  type="checkbox"
                  checked={ceoApproved}
                  onChange={(e) => setCeoApproved(e.target.checked)}
                  className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
                Validation CEO explicite pour transfert inter-département
              </label>
              <button
                type="submit"
                disabled={busy || !assignMissionId || !assignAgentSlug}
                className="justify-self-start rounded-lg border border-nexora-emerald/60 bg-nexora-emerald/10 px-3 py-1.5 font-mono text-xs text-nexora-emerald hover:bg-nexora-emerald/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Attribuer / Réattribuer
              </button>
            </form>

            {activeAssignments.length === 0 ? (
              <p className="py-4 text-center text-xs text-nexora-muted">
                Aucune attribution active.
              </p>
            ) : (
              <div className="space-y-2">
                {activeAssignments.map((assignment) => (
                  <div
                    key={assignment.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-white">{assignment.mission_title}</p>
                      <p className="font-mono text-[10px] text-nexora-muted">
                        {assignment.agent_name} · {assignment.department_slug} · {assignment.reason}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleCancelAssignment(assignment.id)}
                      className="rounded-lg border border-nexora-pink/50 px-2.5 py-1 font-mono text-[10px] text-nexora-pink hover:bg-nexora-pink/10 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      Annuler
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="nexora-panel space-y-3 rounded-2xl p-4">
            <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <UserCheck className="h-3.5 w-3.5 text-nexora-cyan" />
              Responsables supervisés ({leads.length} actif(s) ·{" "}
              {agents?.disabled_specialists_count ?? 0} spécialiste(s) en réserve)
            </h2>
            <div className="space-y-2">
              {leads.map((agent) => (
                <div
                  key={agent.id}
                  className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-white">{agent.display_name}</span>
                    <span className="inline-flex items-center gap-1 rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-2 py-0.5 font-mono text-[10px] text-nexora-emerald">
                      <CheckCircle2 className="h-3 w-3" />
                      {agent.declared_availability}
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                    {agent.role_title} · {agent.department_name} · missions :{" "}
                    {agent.assigned_missions_count} · actives :{" "}
                    {agent.active_assignments_count} · non lus : {agent.unread_messages_count}
                  </p>
                </div>
              ))}
            </div>
            {agents?.note ? (
              <p className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-[11px] text-nexora-muted">
                {agents.note}
              </p>
            ) : null}
          </div>
        </section>

        <section
          aria-labelledby="recent-events-heading"
          className="nexora-panel space-y-3 rounded-2xl p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2
              id="recent-events-heading"
              className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted"
            >
              <Bell className="h-3.5 w-3.5 text-nexora-cyan" />
              Événements récents ({visibleRecentEvents.length})
            </h2>
            <span className="font-mono text-[10px] text-nexora-muted">
              Organisation : {overview?.organization_id ? `#${overview.organization_id.slice(0, 8)}` : "—"}
            </span>
          </div>

          {loading && !overview ? (
            <p className="py-6 text-center text-sm text-nexora-muted">
              Chargement des événements récents...
            </p>
          ) : error && !overview ? (
            <p role="alert" className="py-6 text-center text-sm text-nexora-pink">
              Impossible de charger les événements récents.
            </p>
          ) : visibleRecentEvents.length === 0 ? (
            <p className="py-6 text-center text-sm text-nexora-muted">
              Aucun événement récent enregistré pour cette organisation.
            </p>
          ) : (
            <ul className="max-h-[360px] space-y-2 overflow-y-auto pr-1">
              {visibleRecentEvents.map((ev) => {
                const label = EVENT_LABELS[ev.type] ?? ev.type;
                const isCritical = CRITICAL_EVENTS.has(ev.type);
                const actor = extractEventActor(ev);
                const missionRef = extractEventMission(ev);
                return (
                  <li
                    key={ev.id}
                    className={`rounded-xl border p-3 text-xs ${eventCardBorder(ev.type)}`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        {isCritical ? (
                          <AlertTriangle
                            aria-label="Événement important"
                            className="h-3.5 w-3.5 text-nexora-pink"
                          />
                        ) : null}
                        <span className="font-semibold text-white">{label}</span>
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${eventToneClass(ev.type)}`}
                        >
                          {ev.aggregate_type}
                        </span>
                      </div>
                      <span className="font-mono text-[10px] text-nexora-muted">
                        #{ev.sequence_id} · {formatEventTimestamp(ev.created_at)}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] text-nexora-muted">
                      {actor ? <span>Acteur : {actor}</span> : null}
                      {missionRef ? <span>Mission : {missionRef}</span> : null}
                      {!actor && !missionRef ? (
                        <span>Réf. #{ev.aggregate_id.slice(0, 8)}</span>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>
    </AppShell>
  );
}
