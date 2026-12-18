"use client";

import { motion } from "framer-motion";
import { Activity, AlertTriangle, Bot, Building2, Cpu, Database, RefreshCw, ShieldAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { HealthResponse, OrganizationOverviewResponse } from "@/lib/types";

interface DashboardViewProps {
  userEmail: string;
}

export function DashboardView({ userEmail }: DashboardViewProps) {
  const router = useRouter();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<OrganizationOverviewResponse | null>(null);
  const [selectedDept, setSelectedDept] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [healthResult, overviewResult] = await Promise.all([
        apiRequest<HealthResponse>("/api/health").catch((err) => {
          if (err instanceof ApiError && err.status === 503) {
            return {
              status: "degraded",
              service: "NEXORA",
              environment: "local",
              dependencies: {
                postgresql: { status: "down", latency_ms: null, detail: err.message },
                redis: { status: "down", latency_ms: null, detail: err.message },
              },
            } satisfies HealthResponse;
          }
          throw err;
        }),
        apiRequest<OrganizationOverviewResponse>("/api/organization/overview"),
      ]);
      setHealth(healthResult);
      setOverview(overviewResult);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Erreur lors du chargement du tableau de bord.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const leads = overview?.phase_1_leads ?? [];
  const filteredLeads =
    selectedDept === "all" ? leads : leads.filter((lead) => lead.department_slug === selectedDept);

  return (
    <AppShell userEmail={userEmail}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Siège opérationnel · Phase 1
            </p>
            <h1 className="mt-1 text-2xl font-semibold text-white">
              {overview?.organization?.name ?? "NEXORA"} — Tableau de bord CEO
            </h1>
            <p className="mt-1 text-sm text-nexora-muted">
              {overview?.organization?.vision ??
                "Vue de l'infrastructure, des départements et des cinq agents de pilotage."}
            </p>
          </div>

          <button
            type="button"
            onClick={() => void loadData()}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-3.5 py-2 font-mono text-xs text-nexora-text transition hover:border-nexora-cyan/60 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Actualiser
          </button>
        </div>

        {error ? (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {/* Statut backend & services */}
        <section aria-label="État des services" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="nexora-panel rounded-2xl p-4">
            <div className="flex items-center justify-between text-xs font-mono uppercase tracking-wider text-nexora-muted">
              <span>Backend FastAPI</span>
              <Activity className="h-4 w-4 text-nexora-cyan" />
            </div>
            <p className="mt-2 font-mono text-lg font-semibold text-white">
              {health ? (health.status === "healthy" ? "Connecté" : "Dégradé") : loading ? "Vérification..." : "Hors ligne"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              Env : {health?.environment ?? "—"}
            </p>
          </div>

          <div className="nexora-panel rounded-2xl p-4">
            <div className="flex items-center justify-between text-xs font-mono uppercase tracking-wider text-nexora-muted">
              <span>PostgreSQL</span>
              <Database className="h-4 w-4 text-nexora-violet" />
            </div>
            <p className="mt-2 font-mono text-lg font-semibold text-white">
              {health?.dependencies.postgresql?.status === "up" ? "Opérationnel" : loading ? "..." : "Indisponible"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              Latence :{" "}
              {health?.dependencies.postgresql?.latency_ms != null
                ? `${health.dependencies.postgresql.latency_ms} ms`
                : "—"}
            </p>
          </div>

          <div className="nexora-panel rounded-2xl p-4">
            <div className="flex items-center justify-between text-xs font-mono uppercase tracking-wider text-nexora-muted">
              <span>Redis</span>
              <Cpu className="h-4 w-4 text-nexora-emerald" />
            </div>
            <p className="mt-2 font-mono text-lg font-semibold text-white">
              {health?.dependencies.redis?.status === "up" ? "Opérationnel" : loading ? "..." : "Indisponible"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              Latence :{" "}
              {health?.dependencies.redis?.latency_ms != null
                ? `${health.dependencies.redis.latency_ms} ms`
                : "—"}
            </p>
          </div>

          <div className="nexora-panel rounded-2xl p-4">
            <div className="flex items-center justify-between text-xs font-mono uppercase tracking-wider text-nexora-muted">
              <span>Agents Phase 1</span>
              <Bot className="h-4 w-4 text-nexora-amber" />
            </div>
            <p className="mt-2 font-mono text-lg font-semibold text-white">
              {overview ? `${leads.length} configurés` : loading ? "..." : "—"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              Phase 2 : {overview ? `${overview.phase_2_specialists_count} désactivés` : "—"}
            </p>
          </div>
        </section>

        {/* États vides explicites (aucune donnée fictive) */}
        <section className="grid gap-4 md:grid-cols-2">
          <div className="nexora-panel rounded-2xl p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Missions & Workflows
              </h2>
              <span className="rounded-full border border-nexora-border px-2.5 py-0.5 font-mono text-[11px] text-nexora-muted">
                Phase 3+
              </span>
            </div>
            <p className="mt-3 text-sm text-nexora-text">
              Aucune mission enregistrée. Le moteur d&apos;exécution et la délégation d&apos;Awa seront construits à partir de la Phase 3.
            </p>
          </div>

          <div className="nexora-panel rounded-2xl p-5">
            <div className="flex items-center justify-between">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Approbations CEO en attente
              </h2>
              <ShieldAlert className="h-4 w-4 text-nexora-amber" />
            </div>
            <p className="mt-3 text-sm text-nexora-text">
              Aucune décision en attente. Le circuit d&apos;approbation humaine des actions sensibles sera activé avec la gouvernance opérationnelle.
            </p>
          </div>
        </section>

        {/* Départements */}
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Building2 className="h-4 w-4 text-nexora-cyan" />
              <h2 className="text-lg font-semibold text-white">Départements NEXORA</h2>
            </div>

            <div className="flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => setSelectedDept("all")}
                className={`rounded-full border px-3 py-1 font-mono text-xs transition ${
                  selectedDept === "all"
                    ? "border-nexora-cyan bg-nexora-cyan/15 text-nexora-cyan"
                    : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
                }`}
              >
                Tous ({leads.length})
              </button>
              {(overview?.departments ?? []).map((dept) => (
                <button
                  key={dept.id}
                  type="button"
                  onClick={() => setSelectedDept(dept.slug)}
                  className={`rounded-full border px-3 py-1 font-mono text-xs transition ${
                    selectedDept === dept.slug
                      ? "bg-nexora-panelSoft text-white"
                      : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
                  }`}
                  style={
                    selectedDept === dept.slug ? { borderColor: dept.color_hex } : undefined
                  }
                >
                  {dept.name}
                </button>
              ))}
            </div>
          </div>

          {overview && overview.departments.length === 0 ? (
            <div className="nexora-panel rounded-2xl p-6 text-sm text-nexora-muted">
              Aucun département enregistré en base de données.
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {(overview?.departments ?? []).map((dept) => (
                <button
                  key={dept.id}
                  type="button"
                  onClick={() => setSelectedDept(selectedDept === dept.slug ? "all" : dept.slug)}
                  className="nexora-panel rounded-2xl p-4 text-left transition hover:border-white/30"
                  style={{ borderTopWidth: "3px", borderTopColor: dept.color_hex }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-white">{dept.name}</span>
                    <span
                      className="h-2.5 w-2.5 rounded-full"
                      style={{ backgroundColor: dept.color_hex }}
                    />
                  </div>
                  <p className="mt-2 line-clamp-3 text-xs text-nexora-muted">{dept.mission}</p>
                  <div className="mt-3 flex items-center justify-between font-mono text-[11px] text-nexora-muted">
                    <span>Lead : {dept.active_agents_count}</span>
                    <span>Phase 2 : {dept.planned_agents_count}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>

        {/* Cinq agents de pilotage Phase 1 */}
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold text-white">
              Agents de pilotage (Phase 1)
            </h2>
            <span className="font-mono text-xs text-nexora-muted">
              Référentiel PostgreSQL · exécution inactive en Phase 1
            </span>
          </div>

          {loading && leads.length === 0 ? (
            <div className="nexora-panel rounded-2xl p-6 font-mono text-sm text-nexora-muted">
              Chargement des agents depuis l&apos;API...
            </div>
          ) : filteredLeads.length === 0 ? (
            <div className="nexora-panel rounded-2xl p-6 text-sm text-nexora-muted">
              Aucun agent trouvé pour ce filtre.
            </div>
          ) : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {filteredLeads.map((agent, index) => (
                <motion.article
                  key={agent.id}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.2, delay: index * 0.04 }}
                  className="nexora-panel flex flex-col justify-between rounded-2xl p-5"
                >
                  <div>
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <span
                          className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px]"
                          style={{
                            borderColor: `${agent.department_color}66`,
                            color: agent.department_color,
                          }}
                        >
                          <span
                            className="h-1.5 w-1.5 rounded-full"
                            style={{ backgroundColor: agent.department_color }}
                          />
                          {agent.department_name}
                        </span>
                        <h3 className="mt-2.5 text-lg font-semibold text-white">
                          {agent.display_name}
                        </h3>
                        <p className="font-mono text-xs text-nexora-muted">{agent.role_title}</p>
                      </div>

                      <span className="rounded-full border border-nexora-border bg-nexora-bg px-2.5 py-1 font-mono text-[11px] text-nexora-muted">
                        {agent.is_executable ? "Actif" : "Configuré"}
                      </span>
                    </div>

                    <p className="mt-3 text-sm text-nexora-text/90">{agent.mission}</p>
                  </div>

                  <div className="mt-4 border-t border-nexora-border/70 pt-3 font-mono text-[11px] text-nexora-muted">
                    <span>
                      Rattachement : {agent.reports_to_slug?.toUpperCase() ?? "CEO"} · Phase {agent.phase}
                    </span>
                  </div>
                </motion.article>
              ))}
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
}
