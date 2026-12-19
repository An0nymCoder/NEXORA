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
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { AppShell } from "@/components/AppShell";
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

export function GovernanceView({ userEmail }: GovernanceViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;

  const [requests, setRequests] = useState<GovernanceListResponse | null>(null);
  const [missions, setMissions] = useState<MissionListResponse | null>(null);
  const [selected, setSelected] = useState<GovernanceRequestItem | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [decisionReason, setDecisionReason] = useState(
    "Décision souveraine du CEO fondée sur l'audit Phase 5.",
  );
  const [missionId, setMissionId] = useState("");
  const [missionReason, setMissionReason] = useState(
    "Action de gouvernance CEO sur la préparation de la mission.",
  );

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
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    const qs = params.toString();
    try {
      const [reqRes, missionRes] = await Promise.all([
        apiRequest<GovernanceListResponse>(
          qs ? `/api/governance/requests?${qs}` : "/api/governance/requests",
        ),
        apiRequest<MissionListResponse>("/api/missions"),
      ]);
      setRequests(reqRes);
      setMissions(missionRes);
      setMissionId((current) => current || missionRes.items[0]?.id || "");
      setSelected((current) => {
        if (!current) return null;
        return reqRes.items.find((item) => item.id === current.id) ?? null;
      });
    } catch (err) {
      handleAuthError(err, "Impossible de charger la gouvernance.");
    } finally {
      setLoading(false);
    }
  }, [handleAuthError, statusFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type.startsWith("governance.") ||
        event.type.startsWith("collaboration.") ||
        event.type === "mission.cancelled" ||
        event.type === "mission.status_changed"
      ) {
        void loadAll();
      }
    },
    [loadAll],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function handleDecision(requestId: string, decision: "approve" | "reject") {
    setError(null);
    setNotice(null);
    if (decisionReason.trim().length < 2) {
      setError("Une raison de décision est obligatoire.");
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest<GovernanceDecisionResponse>(
        `/api/governance/requests/${requestId}/decision`,
        {
          method: "POST",
          body: { decision, reason: decisionReason.trim() },
        },
      );
      setNotice(
        `Demande ${res.request.status === "APPROVED" ? "approuvée" : "rejetée"} par le CEO` +
          (res.collaboration_status
            ? ` — collaboration associée : ${res.collaboration_status}.`
            : "."),
      );
      await loadAll();
    } catch (err) {
      handleAuthError(err, "Décision de gouvernance impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleMissionAction(action: "block" | "unblock" | "cancel") {
    setError(null);
    setNotice(null);
    if (!missionId) {
      setError("Sélectionnez une mission.");
      return;
    }
    if (missionReason.trim().length < 2) {
      setError("Une raison de gouvernance est obligatoire.");
      return;
    }
    setBusy(true);
    try {
      const res = await apiRequest<MissionActionResponse>(
        `/api/governance/missions/${missionId}/${action}`,
        {
          method: "POST",
          body: { reason: missionReason.trim() },
        },
      );
      setNotice(
        `Mission ${res.mission_id} : ${res.previous_status} → ${res.new_status} (aucune exécution déclenchée).`,
      );
      await loadAll();
    } catch (err) {
      handleAuthError(err, "Action de gouvernance impossible.");
    } finally {
      setBusy(false);
    }
  }

  const counts = requests?.counts_by_status ?? {};

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Phase 5 · Gouvernance CEO
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Scale className="h-5 w-5 text-nexora-emerald" />
              Décisions et audit de gouvernance
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Seul le CEO peut approuver, rejeter, bloquer, débloquer ou annuler. Chaque décision
              est persistée, auditée et diffusée en temps réel — sans exécution de mission.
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

        <div className="flex items-start gap-2 rounded-xl border border-nexora-pink/40 bg-nexora-pink/10 px-4 py-3 text-xs text-nexora-pink">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            Aucun agent ni utilisateur non-CEO ne peut s&apos;auto-approuver. Les décisions sont
            contrôlées côté backend et les rôles/permissions ne sont jamais modifiables via un
            message ou une collaboration.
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
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
              >
                <option value="">Tous statuts</option>
                <option value="PENDING">PENDING</option>
                <option value="APPROVED">APPROVED</option>
                <option value="REJECTED">REJECTED</option>
                <option value="CANCELLED">CANCELLED</option>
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
                    className={`w-full rounded-xl border p-3 text-left transition ${
                      selected?.id === item.id
                        ? "border-nexora-cyan bg-nexora-panelSoft"
                        : "border-nexora-border bg-nexora-bg/60 hover:border-nexora-violet/50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-white">
                        {item.request_type}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          STATUS_BADGE[item.status] ?? STATUS_BADGE.PENDING
                        }`}
                      >
                        {item.status}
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
          </section>

          <div className="space-y-6">
            <section className="nexora-panel space-y-3 rounded-2xl p-4">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Décision CEO sur la demande sélectionnée
              </h2>
              {!selected ? (
                <p className="py-8 text-center text-xs text-nexora-muted">
                  Sélectionnez une demande pour l&apos;approuver ou la rejeter.
                </p>
              ) : (
                <>
                  <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-white">
                        {selected.request_type}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          STATUS_BADGE[selected.status] ?? STATUS_BADGE.PENDING
                        }`}
                      >
                        {selected.status}
                      </span>
                    </div>
                    <p className="mt-1 text-nexora-muted">
                      {selected.mission_title ?? "Mission non liée"} — {selected.reason}
                    </p>
                    {selected.collaboration_request_id ? (
                      <p className="mt-1 font-mono text-[10px] text-nexora-cyan">
                        Collaboration: {selected.collaboration_request_id}
                      </p>
                    ) : null}
                    {selected.status === "PENDING" ? (
                      <p className="mt-2 flex items-center gap-1 text-[10px] text-nexora-amber">
                        <AlertTriangle className="h-3 w-3" />
                        Approbation CEO requise avant toute acceptation de collaboration.
                      </p>
                    ) : null}
                  </div>
                  <textarea
                    aria-label="Raison de la décision CEO"
                    value={decisionReason}
                    onChange={(e) => setDecisionReason(e.target.value)}
                    rows={2}
                    className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy || selected.status !== "PENDING"}
                      onClick={() => void handleDecision(selected.id, "approve")}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-nexora-emerald/60 bg-nexora-emerald/10 px-3 py-1.5 font-mono text-xs text-nexora-emerald hover:bg-nexora-emerald/20 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approuver (CEO)
                    </button>
                    <button
                      type="button"
                      disabled={busy || selected.status !== "PENDING"}
                      onClick={() => void handleDecision(selected.id, "reject")}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-nexora-pink/60 bg-nexora-pink/10 px-3 py-1.5 font-mono text-xs text-nexora-pink hover:bg-nexora-pink/20 disabled:opacity-50"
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
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
              >
                <option value="">Sélectionner une mission</option>
                {(missions?.items ?? []).map((mission) => (
                  <option key={mission.id} value={mission.id}>
                    {mission.title} ({mission.status})
                  </option>
                ))}
              </select>
              <input
                aria-label="Raison de l'action CEO sur la mission"
                value={missionReason}
                onChange={(e) => setMissionReason(e.target.value)}
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
              />
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy || !missionId}
                  onClick={() => void handleMissionAction("block")}
                  className="rounded-lg border border-nexora-amber/60 bg-nexora-amber/10 px-3 py-1.5 font-mono text-xs text-nexora-amber hover:bg-nexora-amber/20 disabled:opacity-50"
                >
                  Bloquer
                </button>
                <button
                  type="button"
                  disabled={busy || !missionId}
                  onClick={() => void handleMissionAction("unblock")}
                  className="rounded-lg border border-nexora-cyan/60 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/20 disabled:opacity-50"
                >
                  Débloquer (préparation)
                </button>
                <button
                  type="button"
                  disabled={busy || !missionId}
                  onClick={() => void handleMissionAction("cancel")}
                  className="inline-flex items-center gap-1 rounded-lg border border-nexora-pink/60 bg-nexora-pink/10 px-3 py-1.5 font-mono text-xs text-nexora-pink hover:bg-nexora-pink/20 disabled:opacity-50"
                >
                  <Ban className="h-3.5 w-3.5" />
                  Annuler définitivement
                </button>
              </div>
            </section>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
