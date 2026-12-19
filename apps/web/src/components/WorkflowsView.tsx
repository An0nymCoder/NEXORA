"use client";

import { GitBranch, RefreshCw, ShieldAlert, Workflow } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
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

export function WorkflowsView({ userEmail }: WorkflowsViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;

  const [list, setList] = useState<WorkflowListResponse | null>(null);
  const [detail, setDetail] = useState<WorkflowDetail | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedStepId, setSelectedStepId] = useState("");
  const [targetStatus, setTargetStatus] = useState<string>("BLOCKED");
  const [reason, setReason] = useState("Transition de préparation validée par le CEO.");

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

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<WorkflowListResponse>("/api/workflows");
      setList(res);
    } catch (err) {
      handleAuthError(err, "Impossible de charger les workflows.");
    } finally {
      setLoading(false);
    }
  }, [handleAuthError]);

  useEffect(() => {
    void loadList();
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
        void loadList();
        if (selectedId) {
          void loadDetail(selectedId);
        }
      }
    },
    [loadDetail, loadList, selectedId],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function handleTransition(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!detail || !selectedStepId) {
      setError("Sélectionnez une étape de workflow.");
      return;
    }
    setBusy(true);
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
      setNotice(
        `Transition enregistrée : ${res.transition.from_status} → ${res.transition.to_status} (aucune exécution).`,
      );
      await loadList();
    } catch (err) {
      handleAuthError(err, "Transition de préparation refusée.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Phase 5 · Workflows de préparation
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Workflow className="h-5 w-5 text-nexora-violet" />
              Workflows déterministes
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Enchaînements séquentiels et parallèles persistés en PostgreSQL. Seuls les états de
              préparation sont accessibles ; IN_PROGRESS, COMPLETED et FAILED sont interdits en
              Phase 5.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadList()}
            disabled={loading || busy}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted hover:text-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Actualiser
          </button>
        </div>

        <div className="flex items-start gap-2 rounded-xl border border-nexora-amber/40 bg-nexora-amber/10 px-4 py-3 text-xs text-nexora-amber">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            Frontière Phase 5 : une transition READY signifie « préparée pour une future exécution
            Phase 6 », jamais « exécutée ». Toute tentative d&apos;état d&apos;exécution est
            refusée côté backend (HTTP 409).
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
                    className={`w-full rounded-xl border p-3 text-left transition ${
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
                        {item.status}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                      {item.step_count} étape(s) · vague {item.current_wave} · prêtes:{" "}
                      {item.ready_steps} · bloquées: {item.blocked_steps}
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
                      Vague courante {detail.current_wave} · {detail.step_count} étape(s) ·
                      stratégie {detail.strategy}
                    </p>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-1 font-mono text-[11px] ${
                      STATUS_BADGE[detail.status] ?? STATUS_BADGE.ACTIVE
                    }`}
                  >
                    {detail.status}
                  </span>
                </div>

                <div className="space-y-2">
                  <h4 className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                    Étapes ordonnées par vague
                  </h4>
                  {[...detail.steps]
                    .sort((a, b) => a.wave - b.wave || a.sequence - b.sequence)
                    .map((step) => (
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
                              {step.status}
                            </span>
                          </div>
                        </div>
                        <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                          Clé {step.step_key} · agent {step.assigned_agent_slug ?? "non attribué"} ·
                          dépendances {step.depends_on_step_ids.length}
                        </p>
                        <button
                          type="button"
                          onClick={() => setSelectedStepId(step.id)}
                          className="mt-2 rounded-lg border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-muted hover:text-white"
                        >
                          Sélectionner cette étape
                        </button>
                      </div>
                    ))}
                </div>

                <form
                  onSubmit={handleTransition}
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
                      className="min-w-[180px] flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                    >
                      {detail.steps.map((step) => (
                        <option key={step.id} value={step.id}>
                          {step.sequence}. {step.mission_title} ({step.status})
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Statut cible de préparation"
                      value={targetStatus}
                      onChange={(e) => setTargetStatus(e.target.value)}
                      className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                    >
                      {PREPARATION_TARGETS.map((status) => (
                        <option key={status} value={status}>
                          {status}
                        </option>
                      ))}
                    </select>
                  </div>
                  <input
                    aria-label="Raison de la transition"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                  />
                  <button
                    type="submit"
                    disabled={busy || !selectedStepId}
                    className="justify-self-start rounded-lg border border-nexora-violet bg-nexora-violet/20 px-3 py-1.5 font-mono text-xs text-white hover:bg-nexora-violet/35 disabled:opacity-50"
                  >
                    Appliquer la transition
                  </button>
                </form>

                <div className="space-y-2">
                  <h4 className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                    Historique persisté ({detail.transitions.length})
                  </h4>
                  <div className="max-h-[220px] space-y-1.5 overflow-y-auto pr-1">
                    {detail.transitions.map((transition) => (
                      <div
                        key={transition.id}
                        className="rounded-lg border border-nexora-border bg-nexora-bg/60 px-3 py-2 font-mono text-[10px] text-nexora-muted"
                      >
                        <span className="text-nexora-text">
                          {transition.from_status} → {transition.to_status}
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
    </AppShell>
  );
}
