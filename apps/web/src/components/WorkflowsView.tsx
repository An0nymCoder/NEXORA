"use client";

import { GitBranch, RefreshCw, ShieldAlert, Workflow } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  EventEnvelope,
  WorkflowDetail,
  WorkflowListResponse,
  WorkflowStepTransitionResponse,
} from "@/lib/types";

interface WorkflowsViewProps {
  userEmail: string;
}

const PREPARATION_TARGETS = [
  "PENDING_ASSIGNMENT",
  "ASSIGNED",
  "READY",
  "BLOCKED",
  "AWAITING_APPROVAL",
  "CANCELLED",
] as const;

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
  ACTIVE: "Actif",
  ASSIGNED: "Attribuée",
  BLOCKED: "Bloquée",
  PENDING_ASSIGNMENT: "À attribuer",
  AWAITING_APPROVAL: "Validation CEO",
  COMPLETED: "Terminé",
  CANCELLED: "Annulée",
  IN_PROGRESS: "En cours",
  FAILED: "Échouée",
};

export function WorkflowsView({ userEmail }: WorkflowsViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [list, setList] = useState<WorkflowListResponse | null>(null);
  const [detail, setDetail] = useState<WorkflowDetail | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedStepId, setSelectedStepId] = useState("");
  const [targetStatus, setTargetStatus] = useState<string>("READY");
  // Audit integrity: empty reason by default!
  const [reason, setReason] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);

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

  const loadList = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const res = await apiRequest<WorkflowListResponse>("/api/workflows");
        setList(res);
      } catch (err) {
        handleAuthError(err, "Impossible de charger les workflows.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [handleAuthError],
  );

  useEffect(() => {
    void loadList(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadList]);

  const loadDetail = useCallback(
    async (workflowId: string) => {
      try {
        const res = await apiRequest<WorkflowDetail>(`/api/workflows/${workflowId}`);
        setDetail(res);
        setSelectedId(workflowId);
        setSelectedStepId(res.steps[0]?.id ?? "");
      } catch (err) {
        handleAuthError(err, "Impossible de charger le workflow.");
      }
    },
    [handleAuthError],
  );

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type.startsWith("workflow.") ||
        event.type.startsWith("orchestration.") ||
        event.type.startsWith("task.") ||
        event.type === "mission.status_changed" ||
        event.type === "mission.cancelled"
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadList(true);
          if (selectedId) {
            void loadDetail(selectedId);
          }
        }, 300);
      }
    },
    [loadDetail, loadList, selectedId],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  const stepById = useMemo(() => {
    const map = new Map<string, WorkflowDetail["steps"][number]>();
    for (const s of detail?.steps ?? []) {
      map.set(s.id, s);
    }
    return map;
  }, [detail?.steps]);

  const isDestructiveTarget = targetStatus === "BLOCKED" || targetStatus === "CANCELLED";

  async function executeTransition() {
    if (!detail || !selectedStepId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<WorkflowStepTransitionResponse>(
        `/api/workflows/${detail.id}/steps/${selectedStepId}/transition`,
        {
          method: "POST",
          body: {
            target_status: targetStatus,
            reason: reason.trim() || "Transition de préparation.",
          },
        },
      );
      setDetail(res.workflow);
      setReason("");
      setConfirmOpen(false);
      setNotice(
        `Transition enregistrée : ${STATUS_LABEL[res.transition.from_status] ?? res.transition.from_status} → ${STATUS_LABEL[res.transition.to_status] ?? res.transition.to_status}.`,
      );
      await loadList(true);
    } catch (err) {
      setConfirmOpen(false);
      handleAuthError(err, "Transition de préparation refusée.");
    } finally {
      setBusy(false);
    }
  }

  function handleTransitionSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!detail || !selectedStepId) {
      setError("Sélectionnez une étape de workflow.");
      return;
    }
    if (isDestructiveTarget && reason.trim().length < 3) {
      setError("Un motif explicite (3 caractères min.) est obligatoire pour bloquer ou annuler.");
      return;
    }
    if (isDestructiveTarget) {
      setConfirmOpen(true);
      return;
    }
    void executeTransition();
  }

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Orchestration · Workflows
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Workflow className="h-5 w-5 text-nexora-violet" />
              Workflows de préparation
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Enchaînements séquentiels et parallèles ordonnés par vagues avec contrôle des dépendances.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadList(false)}
            disabled={loading || busy}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted hover:text-white disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Actualiser
          </button>
        </div>

        <div className="flex items-start gap-2 rounded-xl border border-nexora-amber/40 bg-nexora-amber/10 px-4 py-3 text-xs text-nexora-amber">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            Séparation préparation / exécution : le statut « Prête » confirme que les prérequis sont satisfaits pour exécution contrôlée, jamais que la tâche a déjà été lancée.
          </p>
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

        <div className="grid gap-6 lg:grid-cols-[1fr_1.25fr]">
          <section className="nexora-panel space-y-3 rounded-2xl p-4">
            <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <GitBranch className="h-3.5 w-3.5 text-nexora-cyan" />
              Workflows ({list?.total ?? 0})
            </h2>
            {loading && !list ? (
              <p className="py-8 text-center text-sm text-nexora-muted">Chargement...</p>
            ) : !list || list.items.length === 0 ? (
              <p className="py-8 text-center text-sm text-nexora-muted">
                Aucun workflow. Initialisez une orchestration depuis la Supervision.
              </p>
            ) : (
              <div className="max-h-[600px] space-y-2 overflow-y-auto pr-1">
                {list.items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => void loadDetail(item.id)}
                    className={`w-full rounded-xl border p-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                      selectedId === item.id
                        ? "border-nexora-cyan bg-nexora-panelSoft"
                        : "border-nexora-border bg-nexora-bg/60 hover:border-nexora-violet/50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-white">{item.name}</span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          STATUS_BADGE[item.status] ?? STATUS_BADGE.ACTIVE
                        }`}
                      >
                        {STATUS_LABEL[item.status] ?? item.status}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                      {item.step_count} étape(s) · vague {item.current_wave} · prêtes :{" "}
                      {item.ready_steps} · bloquées : {item.blocked_steps}
                    </p>
                    <p className="mt-1 text-[11px] text-nexora-muted">{item.mission_title}</p>
                  </button>
                ))}
              </div>
            )}
          </section>

          <section className="nexora-panel space-y-4 rounded-2xl p-4">
            {!detail ? (
              <p className="py-16 text-center text-sm text-nexora-muted">
                Sélectionnez un workflow pour inspecter ses étapes, dépendances et transitions.
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-nexora-border pb-3">
                  <div>
                    <h3 className="text-base font-semibold text-white">{detail.name}</h3>
                    <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                      Vague courante {detail.current_wave} · {detail.step_count} étape(s)
                    </p>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-1 font-mono text-[11px] ${
                      STATUS_BADGE[detail.status] ?? STATUS_BADGE.ACTIVE
                    }`}
                  >
                    {STATUS_LABEL[detail.status] ?? detail.status}
                  </span>
                </div>

                <div className="space-y-2">
                  <h4 className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                    Étapes ordonnées par vague
                  </h4>
                  {[...detail.steps]
                    .sort((a, b) => a.wave - b.wave || a.sequence - b.sequence)
                    .map((step) => {
                      const depLabels = step.depends_on_step_ids.map((depId) => {
                        const dep = stepById.get(depId);
                        return dep
                          ? `${dep.sequence}. ${dep.mission_title}`
                          : `#${depId.slice(0, 8)}`;
                      });
                      return (
                        <div
                          key={step.id}
                          className={`rounded-xl border p-3 text-xs ${
                            selectedStepId === step.id
                              ? "border-nexora-cyan bg-nexora-panelSoft"
                              : "border-nexora-border bg-nexora-bg/60"
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-semibold text-white">
                              {step.sequence}. {step.mission_title}
                            </span>
                            <div className="flex items-center gap-1.5">
                              <span className="rounded-full border border-nexora-violet/40 bg-nexora-violet/10 px-2 py-0.5 font-mono text-[10px] text-nexora-violet">
                                Vague {step.wave}
                                {step.is_parallel ? " · parallèle" : ""}
                              </span>
                              <span
                                className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                                  STATUS_BADGE[step.status] ?? STATUS_BADGE.ACTIVE
                                }`}
                              >
                                {STATUS_LABEL[step.status] ?? step.status}
                              </span>
                            </div>
                          </div>
                          <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                            Agent : {step.assigned_agent_slug ?? "non attribué"}
                          </p>
                          {depLabels.length > 0 ? (
                            <p className="mt-1 font-mono text-[10px] text-nexora-amber">
                              Dépend de : {depLabels.join(" · ")}
                            </p>
                          ) : (
                            <p className="mt-1 font-mono text-[10px] text-nexora-emerald">
                              Aucun prérequis
                            </p>
                          )}
                          <button
                            type="button"
                            onClick={() => setSelectedStepId(step.id)}
                            className="mt-2 rounded-lg border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          >
                            Sélectionner cette étape
                          </button>
                        </div>
                      );
                    })}
                </div>

                <form
                  onSubmit={handleTransitionSubmit}
                  className="grid gap-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3"
                >
                  <p className="font-mono text-[11px] uppercase text-nexora-cyan">
                    Transition de préparation manuelle
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <select
                      aria-label="Étape du workflow"
                      value={selectedStepId}
                      onChange={(e) => setSelectedStepId(e.target.value)}
                      className="min-w-[180px] flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      {detail.steps.map((step) => (
                        <option key={step.id} value={step.id}>
                          {step.sequence}. {step.mission_title} ({STATUS_LABEL[step.status] ?? step.status})
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Statut cible de préparation"
                      value={targetStatus}
                      onChange={(e) => setTargetStatus(e.target.value)}
                      className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      {PREPARATION_TARGETS.map((status) => (
                        <option key={status} value={status}>
                          {STATUS_LABEL[status] ?? status}
                        </option>
                      ))}
                    </select>
                  </div>
                  <input
                    aria-label="Raison de la transition"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder={
                      isDestructiveTarget
                        ? "Motif obligatoire pour bloquer ou annuler..."
                        : "Motif de la transition (optionnel)"
                    }
                    className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                  <button
                    type="submit"
                    disabled={busy || !selectedStepId}
                    className={`justify-self-start rounded-lg border px-3 py-1.5 font-mono text-xs disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                      isDestructiveTarget
                        ? "border-nexora-pink/60 bg-nexora-pink/15 text-nexora-pink hover:bg-nexora-pink/25"
                        : "border-nexora-violet bg-nexora-violet/20 text-white hover:bg-nexora-violet/35"
                    }`}
                  >
                    Appliquer la transition
                  </button>
                </form>

                <div className="space-y-2">
                  <h4 className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                    Historique ({detail.transitions.length})
                  </h4>
                  <div className="max-h-[220px] space-y-1.5 overflow-y-auto pr-1">
                    {detail.transitions.map((transition) => (
                      <div
                        key={transition.id}
                        className="rounded-lg border border-nexora-border bg-nexora-bg/60 px-3 py-2 font-mono text-[10px] text-nexora-muted"
                      >
                        <span className="text-nexora-text">
                          {STATUS_LABEL[transition.from_status] ?? transition.from_status} →{" "}
                          {STATUS_LABEL[transition.to_status] ?? transition.to_status}
                        </span>{" "}
                        · {transition.trigger} · {transition.reason}
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}
          </section>
        </div>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title={
          targetStatus === "CANCELLED"
            ? "Confirmer l'annulation de cette étape"
            : "Confirmer le blocage de cette étape"
        }
        description={`L'étape sélectionnée passera au statut « ${STATUS_LABEL[targetStatus] ?? targetStatus} » avec le motif : "${reason.trim()}".`}
        confirmLabel={targetStatus === "CANCELLED" ? "Annuler l'étape" : "Bloquer l'étape"}
        destructive
        busy={busy}
        onConfirm={() => void executeTransition()}
        onCancel={() => setConfirmOpen(false)}
      />
    </AppShell>
  );
}
