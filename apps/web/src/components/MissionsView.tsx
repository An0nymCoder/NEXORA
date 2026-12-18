"use client";

import { CheckCircle2, ClipboardList, Plus, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { EventEnvelope, MissionListResponse, MissionPriority, MissionSummary } from "@/lib/types";

interface MissionsViewProps {
  userEmail: string;
}

const LEAD_BY_DEPT: Record<string, string> = {
  development: "moussa",
  audiovisual: "fatou",
  "social-media": "aminata",
  opportunities: "cheikh",
  management: "awa",
};

export function MissionsView({ userEmail }: MissionsViewProps) {
  const router = useRouter();
  const [data, setData] = useState<MissionListResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [agentFilter, setAgentFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");

  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [objective, setObjective] = useState("");
  const [ceoRequest, setCeoRequest] = useState("");
  const [deptSlug, setDeptSlug] = useState("development");
  const [priority, setPriority] = useState<MissionPriority>("normal");
  const [requiresApproval, setRequiresApproval] = useState(false);

  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadMissions = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (deptFilter) params.set("department_slug", deptFilter);
    if (agentFilter) params.set("assigned_agent_slug", agentFilter);
    if (priorityFilter) params.set("priority", priorityFilter);

    try {
      const query = params.toString();
      const res = await apiRequest<MissionListResponse>(query ? `/api/missions?${query}` : "/api/missions");
      setData(res);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Impossible de charger les missions.");
    } finally {
      setLoading(false);
    }
  }, [agentFilter, deptFilter, priorityFilter, router, statusFilter]);

  useEffect(() => {
    void loadMissions();
  }, [loadMissions]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type === "mission.created" ||
        event.type === "mission.updated" ||
        event.type === "mission.status_changed" ||
        event.type === "mission.delegated"
      ) {
        void loadMissions();
      }
    },
    [loadMissions],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function handleCreateMission(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (title.trim().length < 3 || objective.trim().length < 3) {
      setError("Titre et objectif requis (3 caractères minimum).");
      return;
    }
    setCreating(true);
    try {
      const created = await apiRequest<MissionSummary>("/api/missions", {
        method: "POST",
        body: {
          title: title.trim(),
          objective: objective.trim(),
          original_ceo_request: ceoRequest.trim() || objective.trim(),
          department_slug: deptSlug,
          assigned_agent_slug: LEAD_BY_DEPT[deptSlug] ?? "awa",
          priority,
          requires_ceo_approval: requiresApproval,
        },
      });
      setTitle("");
      setObjective("");
      setCeoRequest("");
      setRequiresApproval(false);
      setShowCreate(false);
      setNotice(`Mission "${created.title}" créée et assignée à ${created.assigned_agent_name}.`);
      await loadMissions();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Création impossible.");
    } finally {
      setCreating(false);
    }
  }

  const counts = data?.counts_by_status ?? {};

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Orchestration · Suivi Opérationnel
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <ClipboardList className="h-5 w-5 text-nexora-cyan" />
              Centre des missions
            </h1>
          </div>

          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setShowCreate((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3.5 py-2 font-mono text-xs font-medium text-nexora-cyan hover:bg-nexora-cyan/25"
            >
              <Plus className="h-3.5 w-3.5" />
              Nouvelle mission
            </button>
            <button
              type="button"
              onClick={() => void loadMissions()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-panel px-3.5 py-2 font-mono text-xs text-nexora-text"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Actualiser
            </button>
          </div>
        </div>

        {/* Compteurs réels PostgreSQL */}
        <section className="grid gap-3 grid-cols-2 sm:grid-cols-5 font-mono">
          <div className="nexora-panel rounded-2xl p-3.5">
            <p className="text-[11px] text-nexora-muted">En attente</p>
            <p className="mt-1 text-xl font-semibold text-white">
              {(counts.planned ?? 0) + (counts.queued ?? 0) + (counts.awaiting_approval ?? 0)}
            </p>
          </div>
          <div className="nexora-panel rounded-2xl p-3.5">
            <p className="text-[11px] text-nexora-muted">En cours / Revue</p>
            <p className="mt-1 text-xl font-semibold text-nexora-cyan">
              {(counts.running ?? 0) + (counts.review ?? 0)}
            </p>
          </div>
          <div className="nexora-panel rounded-2xl p-3.5">
            <p className="text-[11px] text-nexora-muted">Terminées</p>
            <p className="mt-1 text-xl font-semibold text-nexora-emerald">
              {counts.completed ?? 0}
            </p>
          </div>
          <div className="nexora-panel rounded-2xl p-3.5">
            <p className="text-[11px] text-nexora-muted">Bloquées</p>
            <p className="mt-1 text-xl font-semibold text-nexora-amber">
              {counts.blocked ?? 0}
            </p>
          </div>
          <div className="nexora-panel rounded-2xl p-3.5">
            <p className="text-[11px] text-nexora-muted">Échouées</p>
            <p className="mt-1 text-xl font-semibold text-nexora-pink">
              {counts.failed ?? 0}
            </p>
          </div>
        </section>

        {error ? (
          <div role="alert" className="rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink">
            {error}
          </div>
        ) : null}

        {notice ? (
          <div role="status" className="flex items-center gap-2 rounded-2xl border border-nexora-emerald/50 bg-nexora-emerald/10 p-4 text-sm text-nexora-emerald">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{notice}</span>
          </div>
        ) : null}

        {showCreate ? (
          <form onSubmit={handleCreateMission} className="nexora-panel rounded-2xl p-5 space-y-4">
            <h2 className="text-base font-semibold text-white">Créer une mission directe</h2>
            <div className="grid gap-4 sm:grid-cols-3">
              <input
                aria-label="Titre mission"
                placeholder="Titre de la mission"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white sm:col-span-2"
              />
              <select
                aria-label="Département cible"
                value={deptSlug}
                onChange={(e) => setDeptSlug(e.target.value)}
                className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white"
              >
                <option value="development">Development → Moussa</option>
                <option value="audiovisual">Audiovisual → Fatou</option>
                <option value="social-media">Social Media → Aminata</option>
                <option value="opportunities">Opportunities → Cheikh</option>
                <option value="management">Secrétariat Général → Awa</option>
              </select>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <input
                aria-label="Objectif"
                placeholder="Objectif concret"
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
                className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white"
              />
              <div className="flex items-center gap-3">
                <select
                  aria-label="Priorité"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as MissionPriority)}
                  className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white"
                >
                  <option value="low">Priorité basse</option>
                  <option value="normal">Priorité normale</option>
                  <option value="high">Priorité haute</option>
                  <option value="urgent">Urgent</option>
                </select>
                <label className="flex items-center gap-2 font-mono text-xs text-nexora-muted">
                  <input
                    type="checkbox"
                    checked={requiresApproval}
                    onChange={(e) => setRequiresApproval(e.target.checked)}
                  />
                  Approbation CEO requise
                </label>
              </div>
            </div>
            <input
              aria-label="Demande CEO d'origine"
              placeholder="Demande originale du CEO (optionnelle)"
              value={ceoRequest}
              onChange={(e) => setCeoRequest(e.target.value)}
              className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white"
            />
            <button
              type="submit"
              disabled={creating}
              className="rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs text-nexora-cyan"
            >
              {creating ? "Création..." : "Créer et assigner"}
            </button>
          </form>
        ) : null}

        {/* Filtres */}
        <section className="nexora-panel flex flex-wrap gap-3 rounded-2xl p-4 font-mono text-xs">
          <select
            aria-label="Filtrer par statut"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 text-white"
          >
            <option value="">Tous les statuts</option>
            <option value="planned">planned</option>
            <option value="awaiting_approval">awaiting_approval</option>
            <option value="queued">queued</option>
            <option value="running">running</option>
            <option value="blocked">blocked</option>
            <option value="review">review</option>
            <option value="completed">completed</option>
            <option value="failed">failed</option>
            <option value="cancelled">cancelled</option>
          </select>

          <select
            aria-label="Filtrer par département"
            value={deptFilter}
            onChange={(e) => setDeptFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 text-white"
          >
            <option value="">Tous les départements</option>
            <option value="development">Development</option>
            <option value="audiovisual">Audiovisual</option>
            <option value="social-media">Social Media</option>
            <option value="opportunities">Opportunities</option>
            <option value="management">Secrétariat Général</option>
          </select>

          <select
            aria-label="Filtrer par responsable"
            value={agentFilter}
            onChange={(e) => setAgentFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 text-white"
          >
            <option value="">Tous les responsables</option>
            <option value="awa">Awa</option>
            <option value="moussa">Moussa</option>
            <option value="fatou">Fatou</option>
            <option value="aminata">Aminata</option>
            <option value="cheikh">Cheikh</option>
          </select>

          <select
            aria-label="Filtrer par priorité"
            value={priorityFilter}
            onChange={(e) => setPriorityFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 text-white"
          >
            <option value="">Toutes priorités</option>
            <option value="low">low</option>
            <option value="normal">normal</option>
            <option value="high">high</option>
            <option value="urgent">urgent</option>
          </select>
        </section>

        {/* Liste des missions */}
        <section className="space-y-3">
          {loading && !data ? (
            <div className="nexora-panel rounded-2xl p-6 font-mono text-sm text-nexora-muted">
              Chargement des missions...
            </div>
          ) : (data?.items ?? []).length === 0 ? (
            <div className="nexora-panel rounded-2xl p-6 text-sm text-nexora-muted">
              Aucune mission enregistrée pour ces critères.
            </div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {(data?.items ?? []).map((m) => (
                <Link
                  key={m.id}
                  href={`/missions/${m.id}`}
                  className="nexora-panel rounded-2xl p-4 transition hover:border-white/30"
                  style={{ borderLeftWidth: "3px", borderLeftColor: m.department_color }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="font-semibold text-white">{m.title}</h3>
                    <span className="shrink-0 rounded-full border border-nexora-border px-2.5 py-0.5 font-mono text-[11px] text-nexora-cyan">
                      {m.status}
                    </span>
                  </div>
                  <p className="mt-1.5 line-clamp-2 text-xs text-nexora-muted">{m.objective}</p>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-nexora-muted">
                    <span>
                      {m.department_name} → {m.assigned_agent_name}
                    </span>
                    <span>
                      Priorité : {m.priority} · {m.depends_on_ids.length} dép.
                    </span>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
}
