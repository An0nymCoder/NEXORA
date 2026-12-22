"use client";

import { AlertTriangle, CheckCircle2, ClipboardList, Plus, RefreshCw, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  AgentSummary,
  DepartmentSummary,
  EventEnvelope,
  MissionListResponse,
  MissionPriority,
  MissionStatus,
  MissionSummary,
} from "@/lib/types";

interface MissionsViewProps {
  userEmail: string;
}

const STATUS_LABELS: Record<MissionStatus | string, string> = {
  draft: "Brouillon",
  planned: "Planifiée",
  awaiting_approval: "En attente CEO",
  queued: "En file",
  running: "En cours",
  blocked: "Bloquée",
  review: "En revue",
  completed: "Terminée",
  failed: "Échouée",
  cancelled: "Annulée",
};

const PRIORITY_LABELS: Record<MissionPriority | string, string> = {
  low: "Basse",
  normal: "Normale",
  high: "Haute",
  urgent: "Urgente",
};

export function MissionsView({ userEmail }: MissionsViewProps) {
  const router = useRouter();
  const [data, setData] = useState<MissionListResponse | null>(null);
  const [departments, setDepartments] = useState<DepartmentSummary[]>([]);
  const [agents, setAgents] = useState<AgentSummary[]>([]);

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [agentFilter, setAgentFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");

  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [objective, setObjective] = useState("");
  const [ceoRequest, setCeoRequest] = useState("");
  const [deptSlug, setDeptSlug] = useState("");
  const [assignedAgentSlug, setAssignedAgentSlug] = useState("");
  const [priority, setPriority] = useState<MissionPriority>("normal");
  const [requiresApproval, setRequiresApproval] = useState(false);

  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadDirectory = useCallback(async () => {
    try {
      const [deptsRes, agentsRes] = await Promise.all([
        apiRequest<DepartmentSummary[]>("/api/departments"),
        apiRequest<AgentSummary[]>("/api/agents"),
      ]);
      setDepartments(deptsRes);
      setAgents(agentsRes);
      setDeptSlug((prev) => {
        if (prev) return prev;
        const firstOp = deptsRes.find((d) => d.is_operational) ?? deptsRes[0];
        return firstOp?.slug ?? "";
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(
        err instanceof ApiError
          ? err.message
          : "Impossible de charger la liste des départements et agents.",
      );
    }
  }, [router]);

  useEffect(() => {
    if (!deptSlug) return;
    const dept = departments.find((d) => d.slug === deptSlug);
    if (dept?.lead_slug) {
      setAssignedAgentSlug(dept.lead_slug);
      return;
    }
    const matching = agents.find((a) => a.department_slug === deptSlug && a.is_lead) ??
      agents.find((a) => a.department_slug === deptSlug);
    setAssignedAgentSlug(matching?.slug ?? "");
  }, [deptSlug, departments, agents]);

  const loadMissions = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      const params = new URLSearchParams();
      if (statusFilter) params.set("status", statusFilter);
      if (deptFilter) params.set("department_slug", deptFilter);
      if (agentFilter) params.set("assigned_agent_slug", agentFilter);
      if (priorityFilter) params.set("priority", priorityFilter);

      try {
        const query = params.toString();
        const res = await apiRequest<MissionListResponse>(
          query ? `/api/missions?${query}` : "/api/missions",
        );
        setData(res);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        setError(err instanceof ApiError ? err.message : "Impossible de charger les missions.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [agentFilter, deptFilter, priorityFilter, router, statusFilter],
  );

  useEffect(() => {
    void loadDirectory();
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadDirectory]);

  useEffect(() => {
    void loadMissions(false);
  }, [loadMissions]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type === "mission.created" ||
        event.type === "mission.updated" ||
        event.type === "mission.status_changed" ||
        event.type === "mission.delegated" ||
        event.type === "mission.cancelled"
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadMissions(true);
        }, 300);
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
    if (!deptSlug || !assignedAgentSlug) {
      setError("Veuillez sélectionner un département et un responsable.");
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
          assigned_agent_slug: assignedAgentSlug,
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
      await loadMissions(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Création impossible.");
    } finally {
      setCreating(false);
    }
  }

  const counts = data?.counts_by_status ?? {};

  const filteredItems = useMemo(() => {
    const items = data?.items ?? [];
    const q = searchQuery.trim().toLowerCase();
    if (!q) return items;
    return items.filter((m) =>
      `${m.title} ${m.objective} ${m.department_name} ${m.assigned_agent_name}`
        .toLowerCase()
        .includes(q),
    );
  }, [data?.items, searchQuery]);

  const filterAgents = useMemo(() => {
    const leads = agents.filter((a) => a.is_lead);
    return leads.length > 0 ? leads : agents;
  }, [agents]);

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
              className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3.5 py-2 font-mono text-xs font-medium text-nexora-cyan hover:bg-nexora-cyan/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <Plus className="h-3.5 w-3.5" />
              Nouvelle mission
            </button>
            <button
              type="button"
              onClick={() => void loadMissions(false)}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-panel px-3.5 py-2 font-mono text-xs text-nexora-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Actualiser
            </button>
          </div>
        </div>

        {/* Compteurs */}
        <section className="grid grid-cols-2 gap-3 font-mono sm:grid-cols-4 lg:grid-cols-7">
          <div className="nexora-panel rounded-2xl p-3.5">
            <p className="text-[11px] text-nexora-muted">Brouillons</p>
            <p className="mt-1 text-xl font-semibold text-slate-300">{counts.draft ?? 0}</p>
          </div>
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
            <p className="mt-1 text-xl font-semibold text-nexora-amber">{counts.blocked ?? 0}</p>
          </div>
          <div className="nexora-panel rounded-2xl p-3.5">
            <p className="text-[11px] text-nexora-muted">Échouées</p>
            <p className="mt-1 text-xl font-semibold text-nexora-pink">{counts.failed ?? 0}</p>
          </div>
          <div className="nexora-panel rounded-2xl p-3.5">
            <p className="text-[11px] text-nexora-muted">Annulées</p>
            <p className="mt-1 text-xl font-semibold text-slate-400">{counts.cancelled ?? 0}</p>
          </div>
        </section>

        {error ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {notice ? (
          <div
            role="status"
            className="flex items-center gap-2 rounded-2xl border border-nexora-emerald/50 bg-nexora-emerald/10 p-4 text-sm text-nexora-emerald"
          >
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{notice}</span>
          </div>
        ) : null}

        {showCreate ? (
          <form onSubmit={handleCreateMission} className="nexora-panel space-y-4 rounded-2xl p-5">
            <h2 className="text-base font-semibold text-white">Créer une mission directe</h2>
            <div className="grid gap-4 sm:grid-cols-3">
              <input
                aria-label="Titre mission"
                placeholder="Titre de la mission"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white sm:col-span-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              />
              <select
                aria-label="Département cible"
                value={deptSlug}
                onChange={(e) => setDeptSlug(e.target.value)}
                className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                {departments.map((dept) => (
                  <option key={dept.id} value={dept.slug}>
                    {dept.name}
                    {dept.lead_name ? ` → ${dept.lead_name}` : ""}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              <input
                aria-label="Objectif"
                placeholder="Objectif concret"
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
                className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              />
              <select
                aria-label="Agent assigné"
                value={assignedAgentSlug}
                onChange={(e) => setAssignedAgentSlug(e.target.value)}
                className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                {agents
                  .filter((a) => a.is_enabled || a.department_slug === deptSlug)
                  .map((ag) => (
                    <option key={ag.id} value={ag.slug}>
                      {ag.display_name} ({ag.role_title})
                    </option>
                  ))}
              </select>
              <div className="flex flex-wrap items-center gap-3">
                <select
                  aria-label="Priorité"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as MissionPriority)}
                  className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <option value="low">Priorité basse</option>
                  <option value="normal">Priorité normale</option>
                  <option value="high">Priorité haute</option>
                  <option value="urgent">Urgente</option>
                </select>
                <label className="flex items-center gap-2 font-mono text-xs text-nexora-muted">
                  <input
                    type="checkbox"
                    checked={requiresApproval}
                    onChange={(e) => setRequiresApproval(e.target.checked)}
                    className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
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
              className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            />
            <button
              type="submit"
              disabled={creating}
              className="rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs text-nexora-cyan disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              {creating ? "Création..." : "Créer et assigner"}
            </button>
          </form>
        ) : null}

        {/* Recherche & filtres */}
        <section className="nexora-panel flex flex-wrap items-center gap-3 rounded-2xl p-4 font-mono text-xs">
          <div className="relative min-w-[200px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-2 h-3.5 w-3.5 text-nexora-muted" />
            <input
              type="text"
              aria-label="Rechercher une mission"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Rechercher par titre, objectif ou agent..."
              className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] py-1.5 pl-8 pr-8 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            />
            {searchQuery ? (
              <button
                type="button"
                aria-label="Effacer la recherche"
                onClick={() => setSearchQuery("")}
                className="absolute right-2.5 top-2 rounded text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            ) : null}
          </div>

          <select
            aria-label="Filtrer par statut"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <option value="">Tous les statuts</option>
            {Object.entries(STATUS_LABELS).map(([val, label]) => (
              <option key={val} value={val}>
                {label}
              </option>
            ))}
          </select>

          <select
            aria-label="Filtrer par département"
            value={deptFilter}
            onChange={(e) => setDeptFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <option value="">Tous les départements</option>
            {departments.map((dept) => (
              <option key={dept.id} value={dept.slug}>
                {dept.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filtrer par responsable"
            value={agentFilter}
            onChange={(e) => setAgentFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <option value="">Tous les responsables</option>
            {filterAgents.map((ag) => (
              <option key={ag.id} value={ag.slug}>
                {ag.display_name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filtrer par priorité"
            value={priorityFilter}
            onChange={(e) => setPriorityFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <option value="">Toutes priorités</option>
            {Object.entries(PRIORITY_LABELS).map(([val, label]) => (
              <option key={val} value={val}>
                {label}
              </option>
            ))}
          </select>
        </section>

        {/* Liste des missions */}
        <section className="space-y-3">
          {loading && !data ? (
            <div className="nexora-panel rounded-2xl p-6 font-mono text-sm text-nexora-muted">
              Chargement des missions...
            </div>
          ) : filteredItems.length === 0 ? (
            <div className="nexora-panel rounded-2xl p-6 text-sm text-nexora-muted">
              Aucune mission enregistrée pour ces critères.
            </div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {filteredItems.map((m) => (
                <Link
                  key={m.id}
                  href={`/missions/${m.id}`}
                  className="nexora-panel rounded-2xl p-4 transition hover:border-white/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  style={{ borderLeftWidth: "3px", borderLeftColor: m.department_color }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="font-semibold text-white">{m.title}</h3>
                    <span className="shrink-0 rounded-full border border-nexora-border px-2.5 py-0.5 font-mono text-[11px] text-nexora-cyan">
                      {STATUS_LABELS[m.status] ?? m.status}
                    </span>
                  </div>
                  <p className="mt-1.5 line-clamp-2 text-xs text-nexora-muted">{m.objective}</p>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-nexora-muted">
                    <span>
                      {m.department_name} → {m.assigned_agent_name}
                    </span>
                    <span>
                      Priorité : {PRIORITY_LABELS[m.priority] ?? m.priority} ·{" "}
                      {m.depends_on_ids.length} dép.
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
