"use client";

import {
  Activity,
  AlertTriangle,
  CheckCircle2,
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

export function SupervisionView({ userEmail }: SupervisionViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;

  const [overview, setOverview] = useState<SupervisionOverview | null>(null);
  const [agents, setAgents] = useState<SupervisionAgentsResponse | null>(null);
  const [orchestrations, setOrchestrations] = useState<OrchestrationListResponse | null>(null);
  const [assignments, setAssignments] = useState<AssignmentListResponse | null>(null);
  const [missions, setMissions] = useState<MissionListResponse | null>(null);
  const [detail, setDetail] = useState<OrchestrationDetail | null>(null);
  const [selectedOrchId, setSelectedOrchId] = useState<string | null>(null);

  const [orchMissionId, setOrchMissionId] = useState("");
  const [assignMissionId, setAssignMissionId] = useState("");
  const [assignAgentSlug, setAssignAgentSlug] = useState("moussa");
  const [assignReason, setAssignReason] = useState("Attribution préparatoire validée par le CEO.");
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

  const loadAll = useCallback(async () => {
    setLoading(true);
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
    } catch (err) {
      handleAuthError(err, "Impossible de charger la supervision.");
    } finally {
      setLoading(false);
    }
  }, [handleAuthError]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const loadDetail = useCallback(async (orchestrationId: string) => {
    try {
      const res = await apiRequest<OrchestrationDetail>(
        `/api/orchestrations/${orchestrationId}`,
      );
      setDetail(res);
      setSelectedOrchId(orchestrationId);
    } catch (err) {
      handleAuthError(err, "Impossible de charger l'orchestration.");
    }
  }, [handleAuthError]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type.startsWith("orchestration.") ||
        event.type.startsWith("task.") ||
        event.type.startsWith("workflow.") ||
        event.type === "mission.created" ||
        event.type === "mission.status_changed" ||
        event.type === "mission.cancelled"
      ) {
        void loadAll();
        if (selectedOrchId) {
          void loadDetail(selectedOrchId);
        }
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
          ? `Orchestration existante restituée (${created.task_count} tâches, statut ${created.status}).`
          : `Orchestration préparée : ${created.task_count} tâche(s), statut ${created.status}, aucune exécution lancée.`,
      );
      await loadAll();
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
      setNotice(`Recalcul déterministe effectué : statut ${updated.status}.`);
      await loadAll();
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
    if (!assignMissionId) {
      setError("Sélectionnez une mission à attribuer.");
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
        `Mission attribuée à ${assignment.agent_name} (${assignment.agent_slug}) — statut ${assignment.status}.`,
      );
      setCeoApproved(false);
      await loadAll();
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
      setNotice(`Attribution de ${cancelled.agent_slug} annulée (historique conservé).`);
      await loadAll();
    } catch (err) {
      handleAuthError(err, "Annulation d'attribution impossible.");
    } finally {
      setBusy(false);
    }
  }

  const activeAssignments = assignments?.items.filter((a) => a.status === "ACTIVE") ?? [];
  const leads = agents?.active_leads ?? [];

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Phase 5 · Supervision &amp; Orchestration
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Activity className="h-5 w-5 text-nexora-cyan" />
              Supervision déterministe
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              États réels issus de PostgreSQL. Les tâches sont uniquement préparées (READY) —
              aucune exécution d&apos;agent ou de skill n&apos;est déclenchée en Phase 5.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading || busy}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted hover:text-white disabled:opacity-50"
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

        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              label: "Missions suivies",
              value: overview?.missions_total ?? 0,
              tone: "text-white",
            },
            {
              label: "Orchestrations",
              value: overview?.orchestrations_total ?? 0,
              tone: "text-nexora-cyan",
            },
            {
              label: "Tâches prêtes (préparation)",
              value: overview?.missions_ready_for_execution ?? 0,
              tone: "text-nexora-emerald",
            },
            {
              label: "Approbations en attente",
              value: overview?.pending_governance_requests ?? 0,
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
        </section>

        <section className="grid gap-6 lg:grid-cols-[1.1fr_1fr]">
          <div className="nexora-panel space-y-3 rounded-2xl p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
                <GitBranch className="h-3.5 w-3.5 text-nexora-cyan" />
                Orchestrations ({orchestrations?.total ?? 0})
              </h2>
            </div>

            <form onSubmit={handleCreateOrchestration} className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
              <p className="font-mono text-[11px] uppercase text-nexora-cyan">
                Initialiser une orchestration (sans exécution)
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <select
                  aria-label="Mission à orchestrer"
                  value={orchMissionId}
                  onChange={(e) => setOrchMissionId(e.target.value)}
                  className="min-w-[220px] flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="">Sélectionner une mission</option>
                  {(missions?.items ?? []).map((mission) => (
                    <option key={mission.id} value={mission.id}>
                      {mission.title} ({mission.status})
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={busy || !orchMissionId}
                  className="rounded-lg border border-nexora-violet bg-nexora-violet/20 px-3 py-1.5 font-mono text-xs text-white hover:bg-nexora-violet/35 disabled:opacity-50"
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
                    className={`w-full rounded-xl border p-3 text-left transition ${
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
                        {item.status}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                      {item.task_count} tâche(s) · {item.ready_count} prête(s) ·{" "}
                      {item.blocked_count} bloquée(s) · stratégie {item.strategy}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="nexora-panel space-y-3 rounded-2xl p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Détail &amp; vagues déterministes
              </h2>
              {detail ? (
                <button
                  type="button"
                  onClick={() => void handleRecompute(detail.id)}
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-nexora-border px-2.5 py-1 font-mono text-[11px] text-nexora-cyan hover:border-nexora-cyan/60 disabled:opacity-50"
                >
                  <RefreshCw className="h-3 w-3" />
                  Recalculer
                </button>
              ) : null}
            </div>
            {!detail ? (
              <p className="py-12 text-center text-sm text-nexora-muted">
                Sélectionnez une orchestration pour inspecter ses vagues, dépendances et tâches
                préparées.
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
                      {detail.status}
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                    Tâches: {detail.task_count} · Prêtes: {detail.ready_count} · Bloquées:{" "}
                    {detail.blocked_count} · En attente attribution:{" "}
                    {detail.pending_assignment_count}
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
                              {task.status}
                            </span>
                          </div>
                        </div>
                        <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                          Agent: {task.assigned_agent_slug ?? "non attribué"} · Mission:{" "}
                          {task.mission_status}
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
            <form onSubmit={handleAssign} className="grid gap-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
              <select
                aria-label="Mission à attribuer"
                value={assignMissionId}
                onChange={(e) => setAssignMissionId(e.target.value)}
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
              >
                <option value="">Sélectionner une mission</option>
                {(missions?.items ?? []).map((mission) => (
                  <option key={mission.id} value={mission.id}>
                    {mission.title} ({mission.assigned_agent_slug})
                  </option>
                ))}
              </select>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Agent responsable"
                  value={assignAgentSlug}
                  onChange={(e) => setAssignAgentSlug(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                >
                  {["awa", "moussa", "fatou", "aminata", "cheikh"].map((slug) => (
                    <option key={slug} value={slug}>
                      {slug}
                    </option>
                  ))}
                </select>
                <input
                  aria-label="Raison de l'attribution"
                  value={assignReason}
                  onChange={(e) => setAssignReason(e.target.value)}
                  placeholder="Raison de l'attribution"
                  className="min-w-[180px] flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                />
              </div>
              <label className="flex items-center gap-2 text-[11px] text-nexora-muted">
                <input
                  type="checkbox"
                  checked={ceoApproved}
                  onChange={(e) => setCeoApproved(e.target.checked)}
                />
                Validation CEO explicite pour changement inter-département
              </label>
              <button
                type="submit"
                disabled={busy || !assignMissionId}
                className="justify-self-start rounded-lg border border-nexora-emerald/60 bg-nexora-emerald/10 px-3 py-1.5 font-mono text-xs text-nexora-emerald hover:bg-nexora-emerald/20 disabled:opacity-50"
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
                        {assignment.agent_name} ({assignment.agent_slug}) ·{" "}
                        {assignment.department_slug} · {assignment.reason}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleCancelAssignment(assignment.id)}
                      className="rounded-lg border border-nexora-pink/50 px-2.5 py-1 font-mono text-[10px] text-nexora-pink hover:bg-nexora-pink/10 disabled:opacity-50"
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
              Agents supervisés ({leads.length} leads actifs ·{" "}
              {agents?.disabled_specialists_count ?? 0} spécialistes désactivés)
            </h2>
            <div className="space-y-2">
              {leads.map((agent) => (
                <div
                  key={agent.id}
                  className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-white">
                      {agent.display_name} ({agent.slug})
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-2 py-0.5 font-mono text-[10px] text-nexora-emerald">
                      <CheckCircle2 className="h-3 w-3" />
                      {agent.declared_availability}
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                    {agent.role_title} · {agent.department_name} · missions:{" "}
                    {agent.assigned_missions_count} · attributions actives:{" "}
                    {agent.active_assignments_count} · non lus: {agent.unread_messages_count}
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
      </div>
    </AppShell>
  );
}
