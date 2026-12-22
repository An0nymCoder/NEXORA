"use client";

import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  RefreshCw,
  Scale,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  EventEnvelope,
  GovernanceDecisionResponse,
  GovernanceListResponse,
  GovernanceRequestItem,
  MissionActionResponse,
  MissionListResponse,
} from "@/lib/types";

interface GovernanceViewProps {
  userEmail: string;
}

const STATUS_BADGE: Record<string, string> = {
  PENDING: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  APPROVED: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  REJECTED: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  CANCELLED: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
};

const STATUS_LABEL: Record<string, string> = {
  PENDING: "En attente",
  APPROVED: "Approuvée",
  REJECTED: "Rejetée",
  CANCELLED: "Annulée",
};

const REQUEST_TYPE_LABEL: Record<string, string> = {
  collaboration: "Collaboration inter-équipes",
  collaboration_approval: "Validation de collaboration",
  mission_approval: "Validation de mission",
  mission_execution: "Autorisation d'exécution",
  skill_approval: "Validation de compétence",
  budget_override: "Dérogation budgétaire",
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

function formatPayloadKey(key: string): string {
  return key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

function formatPayloadValue(value: unknown): string {
  if (typeof value === "boolean") return value ? "Oui" : "Non";
  if (value === null || value === undefined) return "—";
  if (typeof value === "string" || typeof value === "number") return String(value);
  if (Array.isArray(value)) return value.map((item) => formatPayloadValue(item)).join(", ") || "—";
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

export function GovernanceView({ userEmail }: GovernanceViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [requests, setRequests] = useState<GovernanceListResponse | null>(null);
  const [missions, setMissions] = useState<MissionListResponse | null>(null);
  const [selected, setSelected] = useState<GovernanceRequestItem | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  // Audit integrity: never prefill CEO decision or mission reasons!
  const [decisionReason, setDecisionReason] = useState("");
  const [missionId, setMissionId] = useState("");
  const [missionReason, setMissionReason] = useState("");

  const [confirmCancelMissionOpen, setConfirmCancelMissionOpen] = useState(false);
  const [confirmRejectOpen, setConfirmRejectOpen] = useState(false);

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
      const params = new URLSearchParams({ page: String(page), page_size: "15" });
      if (statusFilter) params.set("status", statusFilter);
      try {
        const [reqRes, missionRes] = await Promise.all([
          apiRequest<GovernanceListResponse>(`/api/governance/requests?${params.toString()}`),
          apiRequest<MissionListResponse>("/api/missions"),
        ]);
        setRequests(reqRes);
        setMissions(missionRes);
        setMissionId((current) => current || missionRes.items[0]?.id || "");
        setSelected((current) => {
          if (!current) return null;
          return reqRes.items.find((item) => item.id === current.id) ?? current;
        });
      } catch (err) {
        handleAuthError(err, "Impossible de charger la gouvernance.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [handleAuthError, page, statusFilter],
  );

  useEffect(() => {
    void loadAll(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadAll]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type.startsWith("governance.") ||
        event.type.startsWith("collaboration.") ||
        event.type === "mission.cancelled" ||
        event.type === "mission.status_changed"
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadAll(true);
        }, 300);
      }
    },
    [loadAll],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function executeDecision(requestId: string, decision: "approve" | "reject") {
    setError(null);
    setNotice(null);
    const trimmed = decisionReason.trim();
    if (decision === "reject" && trimmed.length < 3) {
      setError("Un motif explicite (3 caractères min.) est obligatoire pour rejeter.");
      setConfirmRejectOpen(false);
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest<GovernanceDecisionResponse>(
        `/api/governance/requests/${requestId}/decision`,
        {
          method: "POST",
          body: { decision, reason: trimmed || "Approuvé par le CEO." },
        },
      );
      setDecisionReason("");
      setConfirmRejectOpen(false);
      setSelected(res.request);
      setNotice(
        `Demande ${res.request.status === "APPROVED" ? "approuvée" : "rejetée"} par le CEO` +
          (res.collaboration_status
            ? ` — collaboration associée : ${STATUS_LABEL[res.collaboration_status] ?? res.collaboration_status}.`
            : "."),
      );
      await loadAll(true);
    } catch (err) {
      setConfirmRejectOpen(false);
      handleAuthError(err, "Décision de gouvernance impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function executeMissionAction(action: "block" | "unblock" | "cancel") {
    setError(null);
    setNotice(null);
    if (!missionId) {
      setError("Sélectionnez une mission.");
      setConfirmCancelMissionOpen(false);
      return;
    }
    const trimmed = missionReason.trim();
    if ((action === "block" || action === "cancel") && trimmed.length < 3) {
      setError("Un motif explicite (3 caractères min.) est obligatoire pour bloquer ou annuler.");
      setConfirmCancelMissionOpen(false);
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest<MissionActionResponse>(
        `/api/governance/missions/${missionId}/${action}`,
        {
          method: "POST",
          body: { reason: trimmed || "Déblocage validé par le CEO." },
        },
      );
      setMissionReason("");
      setConfirmCancelMissionOpen(false);
      setNotice(
        `Mission #${res.mission_id.slice(0, 8)} : ${MISSION_STATUS_LABEL[res.previous_status] ?? res.previous_status} → ${MISSION_STATUS_LABEL[res.new_status] ?? res.new_status}.`,
      );
      await loadAll(true);
    } catch (err) {
      setConfirmCancelMissionOpen(false);
      handleAuthError(err, "Action de gouvernance impossible.");
    } finally {
      setBusy(false);
    }
  }

  const counts = requests?.counts_by_status ?? {};
  const totalPages = requests ? Math.max(1, Math.ceil(requests.total / requests.page_size)) : 1;
  const payloadEntries = selected ? Object.entries(selected.payload ?? {}) : [];

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Autorité souveraine · Direction
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Scale className="h-5 w-5 text-nexora-emerald" />
              Décisions et gouvernance CEO
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Examinez le contexte complet de chaque demande avant d&apos;approuver, rejeter, bloquer ou annuler.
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

        <div className="flex items-start gap-2 rounded-xl border border-nexora-pink/40 bg-nexora-pink/10 px-4 py-3 text-xs text-nexora-pink">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            Aucun agent ni compte non-CEO ne peut s&apos;auto-approuver. Toutes les décisions sont vérifiées côté serveur et conservées dans le journal d&apos;audit.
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

        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            { label: "En attente", value: counts.PENDING ?? 0, tone: "text-nexora-amber" },
            { label: "Approuvées", value: counts.APPROVED ?? 0, tone: "text-nexora-emerald" },
            { label: "Rejetées", value: counts.REJECTED ?? 0, tone: "text-nexora-pink" },
            { label: "Total historique", value: requests?.total ?? 0, tone: "text-white" },
          ].map((kpi) => (
            <div key={kpi.label} className="nexora-panel rounded-2xl p-4">
              <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                {kpi.label}
              </p>
              <p className={`mt-1 text-2xl font-semibold ${kpi.tone}`}>{kpi.value}</p>
            </div>
          ))}
        </section>

        <div className="grid gap-6 lg:grid-cols-[1.15fr_1fr]">
          <section className="nexora-panel space-y-3 rounded-2xl p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Demandes de gouvernance ({requests?.total ?? 0})
              </h2>
              <select
                aria-label="Filtrer les demandes par statut"
                value={statusFilter}
                onChange={(e) => {
                  setPage(1);
                  setStatusFilter(e.target.value);
                }}
                className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <option value="">Tous statuts</option>
                <option value="PENDING">En attente</option>
                <option value="APPROVED">Approuvée</option>
                <option value="REJECTED">Rejetée</option>
                <option value="CANCELLED">Annulée</option>
              </select>
            </div>

            {loading && !requests ? (
              <p className="py-8 text-center text-sm text-nexora-muted">Chargement...</p>
            ) : !requests || requests.items.length === 0 ? (
              <p className="py-8 text-center text-sm text-nexora-muted">
                Aucune demande de gouvernance pour ces critères.
              </p>
            ) : (
              <div className="max-h-[520px] space-y-2 overflow-y-auto pr-1">
                {requests.items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelected(item)}
                    className={`w-full rounded-xl border p-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                      selected?.id === item.id
                        ? "border-nexora-cyan bg-nexora-panelSoft"
                        : "border-nexora-border bg-nexora-bg/60 hover:border-nexora-violet/50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-white">
                        {REQUEST_TYPE_LABEL[item.request_type.toLowerCase()] ?? item.request_type}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          STATUS_BADGE[item.status] ?? STATUS_BADGE.PENDING
                        }`}
                      >
                        {STATUS_LABEL[item.status] ?? item.status}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-nexora-muted">
                      {item.mission_title ?? "Mission non liée"} — {item.reason}
                    </p>
                    {item.decision_reason ? (
                      <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                        Décision : {item.decision_reason}
                      </p>
                    ) : null}
                  </button>
                ))}
              </div>
            )}

            {/* Pagination */}
            <div className="flex items-center justify-between border-t border-nexora-border pt-3 font-mono text-xs text-nexora-muted">
              <span>
                Page {requests?.page ?? page} / {totalPages} ({requests?.total ?? 0} demandes)
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="rounded-lg border border-nexora-border px-3 py-1 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  Précédent
                </button>
                <button
                  type="button"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                  className="rounded-lg border border-nexora-border px-3 py-1 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  Suivant
                </button>
              </div>
            </div>
          </section>

          <div className="space-y-6">
            <section className="nexora-panel space-y-3 rounded-2xl p-4">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Détail &amp; Décision CEO
              </h2>
              {!selected ? (
                <p className="py-8 text-center text-xs text-nexora-muted">
                  Sélectionnez une demande pour inspecter son contenu avant décision.
                </p>
              ) : (
                <>
                  <div className="space-y-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-white">
                        {REQUEST_TYPE_LABEL[selected.request_type.toLowerCase()] ??
                          selected.request_type}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          STATUS_BADGE[selected.status] ?? STATUS_BADGE.PENDING
                        }`}
                      >
                        {STATUS_LABEL[selected.status] ?? selected.status}
                      </span>
                    </div>
                    <p className="text-nexora-muted">
                      {selected.mission_title ?? "Mission non liée"} — {selected.reason}
                    </p>
                    <p className="font-mono text-[10px] text-nexora-muted">
                      Créée le {new Date(selected.created_at).toLocaleString("fr-FR")}
                      {selected.decided_at
                        ? ` · Tranchée le ${new Date(selected.decided_at).toLocaleString("fr-FR")}`
                        : ""}
                    </p>
                    {selected.collaboration_request_id ? (
                      <p className="font-mono text-[10px] text-nexora-cyan">
                        Liée à :{" "}
                        <Link
                          href="/collaboration"
                          className="underline hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                        >
                          Collaboration #{selected.collaboration_request_id.slice(0, 8)} →
                        </Link>
                      </p>
                    ) : null}
                    {selected.status === "PENDING" ? (
                      <p className="flex items-center gap-1 text-[10px] text-nexora-amber">
                        <AlertTriangle className="h-3 w-3" />
                        Vérifiez attentivement les éléments ci-dessous avant de valider.
                      </p>
                    ) : null}
                  </div>

                  {/* Contenu détaillé de la demande (payload lisible) */}
                  <div className="space-y-1.5 rounded-xl border border-nexora-cyan/30 bg-[#0d1120] p-3 text-xs">
                    <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-cyan">
                      Détails soumis pour validation
                    </p>
                    {payloadEntries.length === 0 ? (
                      <p className="text-nexora-muted">Aucun détail complémentaire fourni.</p>
                    ) : (
                      <dl className="grid gap-1.5">
                        {payloadEntries.map(([key, value]) => (
                          <div
                            key={key}
                            className="flex flex-wrap justify-between gap-2 rounded-lg border border-nexora-border/60 bg-nexora-bg/60 px-2.5 py-1.5"
                          >
                            <dt className="font-mono text-[11px] text-nexora-muted">
                              {formatPayloadKey(key)}
                            </dt>
                            <dd className="max-w-[260px] break-words text-right text-[11px] text-white">
                              {formatPayloadValue(value)}
                            </dd>
                          </div>
                        ))}
                      </dl>
                    )}
                  </div>

                  <textarea
                    aria-label="Raison de la décision CEO"
                    value={decisionReason}
                    onChange={(e) => setDecisionReason(e.target.value)}
                    rows={2}
                    placeholder="Saisissez votre motivation (obligatoire pour rejeter)..."
                    className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy || selected.status !== "PENDING"}
                      onClick={() => void executeDecision(selected.id, "approve")}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-nexora-emerald/60 bg-nexora-emerald/10 px-3 py-1.5 font-mono text-xs text-nexora-emerald hover:bg-nexora-emerald/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approuver (CEO)
                    </button>
                    <button
                      type="button"
                      disabled={busy || selected.status !== "PENDING"}
                      onClick={() => {
                        setError(null);
                        if (decisionReason.trim().length < 3) {
                          setError(
                            "Un motif explicite (3 caractères min.) est obligatoire pour rejeter.",
                          );
                          return;
                        }
                        setConfirmRejectOpen(true);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-nexora-pink/60 bg-nexora-pink/10 px-3 py-1.5 font-mono text-xs text-nexora-pink hover:bg-nexora-pink/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Rejeter (CEO)
                    </button>
                  </div>
                </>
              )}
            </section>

            <section className="nexora-panel space-y-3 rounded-2xl p-4">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Actions CEO sur une mission
              </h2>
              <select
                aria-label="Mission à gouverner"
                value={missionId}
                onChange={(e) => setMissionId(e.target.value)}
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <option value="">Sélectionner une mission</option>
                {(missions?.items ?? []).map((mission) => (
                  <option key={mission.id} value={mission.id}>
                    {mission.title} ({MISSION_STATUS_LABEL[mission.status] ?? mission.status})
                  </option>
                ))}
              </select>
              <input
                aria-label="Raison de l'action CEO sur la mission"
                value={missionReason}
                onChange={(e) => setMissionReason(e.target.value)}
                placeholder="Motif de l'intervention (obligatoire pour bloquer / annuler)"
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              />
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy || !missionId}
                  onClick={() => void executeMissionAction("block")}
                  className="rounded-lg border border-nexora-amber/60 bg-nexora-amber/10 px-3 py-1.5 font-mono text-xs text-nexora-amber hover:bg-nexora-amber/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  Bloquer
                </button>
                <button
                  type="button"
                  disabled={busy || !missionId}
                  onClick={() => void executeMissionAction("unblock")}
                  className="rounded-lg border border-nexora-cyan/60 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  Débloquer
                </button>
                <button
                  type="button"
                  disabled={busy || !missionId}
                  onClick={() => {
                    setError(null);
                    if (missionReason.trim().length < 3) {
                      setError(
                        "Un motif explicite (3 caractères min.) est obligatoire pour annuler définitivement.",
                      );
                      return;
                    }
                    setConfirmCancelMissionOpen(true);
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border border-nexora-pink/60 bg-nexora-pink/10 px-3 py-1.5 font-mono text-xs text-nexora-pink hover:bg-nexora-pink/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <Ban className="h-3.5 w-3.5" />
                  Annuler définitivement
                </button>
              </div>
            </section>
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={confirmRejectOpen}
        title="Confirmer le rejet de la demande"
        description={`Cette demande sera marquée rejetée avec le motif : "${decisionReason.trim()}".`}
        confirmLabel="Confirmer le rejet"
        destructive
        busy={busy}
        onConfirm={() => {
          if (selected) void executeDecision(selected.id, "reject");
        }}
        onCancel={() => setConfirmRejectOpen(false)}
      />

      <ConfirmDialog
        open={confirmCancelMissionOpen}
        title="Annuler définitivement cette mission"
        description={`Cette action est irréversible. Motif : "${missionReason.trim()}".`}
        confirmLabel="Annuler définitivement"
        destructive
        busy={busy}
        onConfirm={() => void executeMissionAction("cancel")}
        onCancel={() => setConfirmCancelMissionOpen(false)}
      />
    </AppShell>
  );
}
