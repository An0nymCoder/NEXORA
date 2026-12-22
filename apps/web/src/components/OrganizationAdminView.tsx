"use client";

import { Building2, CheckCircle2, Lock, Search, Save, Users, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  AgentSummary,
  EventEnvelope,
  OrganizationOverviewResponse,
  OrganizationSummary,
} from "@/lib/types";

interface OrganizationAdminViewProps {
  userEmail: string;
}

const AGENT_STATUS_LABELS: Record<string, string> = {
  available: "Disponible",
  active: "Actif",
  ready: "Prêt",
  idle: "En veille",
  busy: "Occupé",
  working: "En mission",
  planning: "Planification",
  collaborating: "En collaboration",
  waiting: "En attente",
  paused: "En pause",
  offline: "Hors ligne",
  disabled: "En réserve",
  planned: "Planifié",
};

function formatAgentStatus(status: string, isEnabled: boolean): string {
  if (!isEnabled) return "En réserve";
  return AGENT_STATUS_LABELS[status.toLowerCase()] ?? status;
}

export function OrganizationAdminView({ userEmail }: OrganizationAdminViewProps) {
  const router = useRouter();
  const [overview, setOverview] = useState<OrganizationOverviewResponse | null>(null);
  const [name, setName] = useState("");
  const [vision, setVision] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [roleFilter, setRoleFilter] = useState<"all" | "lead" | "specialist">("all");
  const [deptFilter, setDeptFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");

  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadOverview = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const data = await apiRequest<OrganizationOverviewResponse>("/api/organization/overview");
        setOverview(data);
        if (data.organization) {
          setName(data.organization.name);
          setVision(data.organization.vision);
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        setError(err instanceof ApiError ? err.message : "Impossible de charger l'organisation.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [router],
  );

  useEffect(() => {
    void loadOverview(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadOverview]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type === "organization.updated" ||
        event.type === "department.updated" ||
        event.type === "agent.updated"
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadOverview(true);
        }, 300);
      }
    },
    [loadOverview],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (name.trim().length < 2) {
      setError("Le nom de l'organisation doit contenir au moins 2 caractères.");
      return;
    }
    if (vision.trim().length < 5) {
      setError("La vision doit contenir au moins 5 caractères.");
      return;
    }
    setConfirmOpen(true);
  }

  async function confirmSave() {
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<OrganizationSummary>("/api/organization", {
        method: "PATCH",
        body: { name: name.trim(), vision: vision.trim() },
      });
      setNotice(`Organisation « ${updated.name} » mise à jour et journalisée.`);
      setConfirmOpen(false);
      await loadOverview(true);
    } catch (err) {
      setConfirmOpen(false);
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Erreur lors de la mise à jour.");
    } finally {
      setSaving(false);
    }
  }

  const allAgents: AgentSummary[] = useMemo(
    () => [...(overview?.phase_1_leads ?? []), ...(overview?.phase_2_specialists ?? [])],
    [overview?.phase_1_leads, overview?.phase_2_specialists],
  );

  const leadCount = useMemo(() => allAgents.filter((a) => a.is_lead).length, [allAgents]);
  const specialistCount = allAgents.length - leadCount;

  const filteredAgents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return allAgents.filter((ag) => {
      if (roleFilter === "lead" && !ag.is_lead) return false;
      if (roleFilter === "specialist" && ag.is_lead) return false;
      if (deptFilter !== "all" && ag.department_slug !== deptFilter) return false;
      if (q) {
        const hay = `${ag.display_name} ${ag.role_title} ${ag.department_name} ${ag.slug}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [allAgents, roleFilter, deptFilter, searchQuery]);

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
            Administration · Organisation
          </p>
          <h1 className="mt-1 text-2xl font-semibold text-white">
            Gestion de l&apos;organisation NEXORA
          </h1>
        </div>

        {error ? (
          <div
            role="alert"
            className="rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink"
          >
            {error}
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

        {/* Formulaire organisation */}
        <section className="nexora-panel rounded-2xl p-6">
          <div className="mb-4 flex items-center gap-2">
            <Building2 className="h-4 w-4 text-nexora-cyan" />
            <h2 className="text-lg font-semibold text-white">
              Identité &amp; Vision de l&apos;entreprise
            </h2>
          </div>

          {loading && !overview ? (
            <p className="font-mono text-sm text-nexora-muted">Chargement...</p>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label
                  htmlFor="org-name"
                  className="mb-1.5 block font-mono text-xs uppercase tracking-wider text-nexora-muted"
                >
                  Nom de l&apos;organisation
                </label>
                <input
                  id="org-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2.5 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>

              <div>
                <label
                  htmlFor="org-vision"
                  className="mb-1.5 block font-mono text-xs uppercase tracking-wider text-nexora-muted"
                >
                  Vision stratégique
                </label>
                <textarea
                  id="org-vision"
                  rows={3}
                  value={vision}
                  onChange={(e) => setVision(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2.5 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>

              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-2 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <Save className="h-3.5 w-3.5" />
                Enregistrer les modifications
              </button>
            </form>
          )}
        </section>

        {/* Départements */}
        <section className="nexora-panel space-y-4 rounded-2xl p-6">
          <h2 className="text-lg font-semibold text-white">
            Départements ({overview?.departments.length ?? 0})
          </h2>
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {(overview?.departments ?? []).map((dept) => (
              <Link
                key={dept.id}
                href={`/departments/${dept.id}`}
                className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-4 transition hover:border-white/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                style={{ borderLeftWidth: "3px", borderLeftColor: dept.color_hex }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-white">{dept.name}</span>
                  <span className="rounded-full border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-cyan">
                    {dept.is_operational ? "Opérationnel" : "Direction transversale"}
                  </span>
                </div>
                <p className="mt-2 line-clamp-2 text-xs text-nexora-muted">{dept.mission}</p>
                <p className="mt-3 font-mono text-[11px] text-nexora-muted">
                  Responsable : {dept.lead_name ?? "—"} · Actifs : {dept.active_agents_count} · En réserve :{" "}
                  {dept.planned_agents_count}
                </p>
              </Link>
            ))}
          </div>
        </section>

        {/* Référentiel complet des agents */}
        <section className="nexora-panel space-y-4 rounded-2xl p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Users className="h-4 w-4 text-nexora-violet" />
              <h2 className="text-lg font-semibold text-white">
                Référentiel des agents ({filteredAgents.length} / {allAgents.length})
              </h2>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  { val: "all", label: `Tous (${allAgents.length})` },
                  { val: "lead", label: `Responsables (${leadCount})` },
                  { val: "specialist", label: `Spécialistes (${specialistCount})` },
                ] as const
              ).map((item) => (
                <button
                  key={item.val}
                  type="button"
                  onClick={() => setRoleFilter(item.val)}
                  className={`rounded-full border px-3 py-1 font-mono text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                    roleFilter === item.val
                      ? "border-nexora-violet bg-nexora-violet/20 text-white"
                      : "border-nexora-border bg-nexora-bg text-nexora-muted hover:text-white"
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[200px] flex-1">
              <Search className="pointer-events-none absolute left-3 top-2 h-3.5 w-3.5 text-nexora-muted" />
              <input
                type="text"
                aria-label="Rechercher un agent"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Rechercher par nom, rôle ou département..."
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
              aria-label="Filtrer par département"
              value={deptFilter}
              onChange={(e) => setDeptFilter(e.target.value)}
              className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <option value="all">Tous les départements</option>
              {(overview?.departments ?? []).map((dept) => (
                <option key={dept.id} value={dept.slug}>
                  {dept.name}
                </option>
              ))}
            </select>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-nexora-border font-mono text-xs uppercase text-nexora-muted">
                  <th className="py-2 pr-4">Agent</th>
                  <th className="py-2 pr-4">Département</th>
                  <th className="py-2 pr-4">Supérieur</th>
                  <th className="py-2 pr-4">Niveau</th>
                  <th className="py-2 pr-4">Statut</th>
                  <th className="py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-nexora-border/50">
                {filteredAgents.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-xs text-nexora-muted">
                      Aucun agent ne correspond à vos critères.
                    </td>
                  </tr>
                ) : (
                  filteredAgents.map((ag) => (
                    <tr key={ag.id} className="hover:bg-white/[0.02]">
                      <td className="py-2.5 pr-4">
                        <p className="font-medium text-white">{ag.display_name}</p>
                        <p className="font-mono text-xs text-nexora-muted">{ag.role_title}</p>
                      </td>
                      <td
                        className="py-2.5 pr-4 font-mono text-xs"
                        style={{ color: ag.department_color }}
                      >
                        {ag.department_name}
                      </td>
                      <td className="py-2.5 pr-4 font-mono text-xs text-nexora-muted">
                        {ag.reports_to_slug?.toUpperCase() ?? "CEO"}
                      </td>
                      <td className="py-2.5 pr-4 font-mono text-xs text-nexora-text">
                        {ag.is_lead ? "Responsable" : "Spécialiste"}
                      </td>
                      <td className="py-2.5 pr-4">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${
                              ag.is_enabled
                                ? "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald"
                                : "border-nexora-border text-nexora-muted"
                            }`}
                          >
                            {formatAgentStatus(ag.status, ag.is_enabled)}
                          </span>
                          {!ag.is_executable ? (
                            <span
                              title="Exécution autonome verrouillée"
                              className="inline-flex items-center gap-1 rounded-full border border-nexora-amber/40 bg-nexora-amber/10 px-2 py-0.5 font-mono text-[10px] text-nexora-amber"
                            >
                              <Lock className="h-2.5 w-2.5" />
                              Supervisé
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td className="py-2.5 text-right">
                        <Link
                          href={`/agents/${ag.id}`}
                          className="font-mono text-xs text-nexora-cyan hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                        >
                          Fiche →
                        </Link>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Confirmer la modification de l'organisation"
        description="Les informations de l'entreprise seront enregistrées, tracées dans le journal d'audit et partagées en temps réel."
        confirmLabel="Enregistrer"
        busy={saving}
        onConfirm={() => void confirmSave()}
        onCancel={() => setConfirmOpen(false)}
      />
    </AppShell>
  );
}
