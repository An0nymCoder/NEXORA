"use client";

import { motion } from "framer-motion";
import {
  Activity,
  AlertTriangle,
  Bot,
  Building2,
  ChevronRight,
  ClipboardList,
  Cpu,
  Crown,
  Database,
  MessageSquareCode,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  EventEnvelope,
  HealthResponse,
  MissionListResponse,
  OrganizationOverviewResponse,
} from "@/lib/types";

interface DashboardViewProps {
  userEmail: string;
}

export function DashboardView({ userEmail }: DashboardViewProps) {
  const router = useRouter();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<OrganizationOverviewResponse | null>(null);
  const [missionsSummary, setMissionsSummary] = useState<MissionListResponse | null>(null);
  const [selectedDept, setSelectedDept] = useState<string>("all");
  const [showSpecialists, setShowSpecialists] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastLiveEvent, setLastLiveEvent] = useState<EventEnvelope | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [healthResult, overviewResult, missionsResult] = await Promise.all([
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
        apiRequest<MissionListResponse>("/api/missions").catch(() => null),
      ]);
      setHealth(healthResult);
      setOverview(overviewResult);
      if (missionsResult) {
        setMissionsSummary(missionsResult);
      }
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

  const handleSseEvent = useCallback(
    (event: EventEnvelope) => {
      setLastLiveEvent(event);
      if (
        event.type === "organization.updated" ||
        event.type === "department.updated" ||
        event.type === "agent.updated" ||
        event.type === "agent.status_changed" ||
        event.type === "system.health_changed" ||
        event.type === "mission.created" ||
        event.type === "mission.updated" ||
        event.type === "mission.status_changed" ||
        event.type === "mission.delegated"
      ) {
        void loadData();
      }
    },
    [loadData],
  );

  const { status: sseStatus, reconnect: reconnectSse } = useNexoraEvents({
    enabled: true,
    onEvent: handleSseEvent,
  });

  const departments = overview?.departments ?? [];
  const managementDept = departments.find((d) => !d.is_operational || d.slug === "management");
  const operationalDepts = departments.filter((d) => d.is_operational && d.slug !== "management");

  const leads = overview?.phase_1_leads ?? [];
  const awaAgent = leads.find((a) => a.slug === "awa");
  const specialists = overview?.phase_2_specialists ?? [];

  const visibleOperationalDepts =
    selectedDept === "all"
      ? operationalDepts
      : operationalDepts.filter((d) => d.slug === selectedDept);

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnectSse}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Siège opérationnel · Phase 2
            </p>
            <h1 className="mt-1 text-2xl font-semibold text-white">
              {overview?.organization?.name ?? "NEXORA"} — Organigramme & Gouvernance
            </h1>
            <p className="mt-1 text-sm text-nexora-muted">
              {overview?.organization?.vision ??
                "Vue temps réel de l'organisation, des responsables et des spécialistes."}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/organization"
              className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-violet/50 bg-nexora-violet/15 px-3.5 py-2 font-mono text-xs text-nexora-violet transition hover:bg-nexora-violet/25"
            >
              Administrer l&apos;organisation
              <ChevronRight className="h-3.5 w-3.5" />
            </Link>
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
        </div>

        {lastLiveEvent ? (
          <div className="flex items-center justify-between rounded-xl border border-nexora-cyan/30 bg-nexora-cyan/5 px-4 py-2 font-mono text-xs text-nexora-cyan">
            <span>
              Dernier événement SSE #{lastLiveEvent.sequence_id} : {lastLiveEvent.type}
            </span>
            <span className="text-nexora-muted">
              {new Date(lastLiveEvent.created_at).toLocaleTimeString("fr-FR")}
            </span>
          </div>
        ) : null}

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
            <div className="flex items-center justify-between font-mono text-xs uppercase tracking-wider text-nexora-muted">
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
            <div className="flex items-center justify-between font-mono text-xs uppercase tracking-wider text-nexora-muted">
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
            <div className="flex items-center justify-between font-mono text-xs uppercase tracking-wider text-nexora-muted">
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
            <div className="flex items-center justify-between font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <span>Effectif Référencé</span>
              <Bot className="h-4 w-4 text-nexora-amber" />
            </div>
            <p className="mt-2 font-mono text-lg font-semibold text-white">
              {overview ? `${leads.length} leads · ${overview.phase_2_specialists_count} spécialistes` : "—"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              Spécialistes actifs : {overview ? overview.phase_2_enabled_count : "—"} (verrouillés)
            </p>
          </div>
        </section>

        {/* Organigramme hiérarchique réel : CEO -> Awa (Direction transversale) -> 4 Départements opérationnels */}
        <section aria-label="Organigramme hiérarchique" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Building2 className="h-4 w-4 text-nexora-cyan" />
              <h2 className="text-lg font-semibold text-white">Hiérarchie organisationnelle NEXORA</h2>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowSpecialists((prev) => !prev)}
                className="rounded-full border border-nexora-border bg-nexora-panel px-3 py-1 font-mono text-xs text-nexora-muted transition hover:text-white"
              >
                {showSpecialists ? "Masquer les 18 spécialistes" : "Afficher les 18 spécialistes"}
              </button>
              <button
                type="button"
                onClick={() => setSelectedDept("all")}
                className={`rounded-full border px-3 py-1 font-mono text-xs transition ${
                  selectedDept === "all"
                    ? "border-nexora-cyan bg-nexora-cyan/15 text-nexora-cyan"
                    : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
                }`}
              >
                Tous ({operationalDepts.length})
              </button>
              {operationalDepts.map((dept) => (
                <button
                  key={dept.id}
                  type="button"
                  onClick={() => setSelectedDept(selectedDept === dept.slug ? "all" : dept.slug)}
                  className={`rounded-full border px-3 py-1 font-mono text-xs transition ${
                    selectedDept === dept.slug
                      ? "bg-nexora-panelSoft text-white"
                      : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
                  }`}
                  style={selectedDept === dept.slug ? { borderColor: dept.color_hex } : undefined}
                >
                  {dept.name}
                </button>
              ))}
            </div>
          </div>

          {/* Niveau 1 : CEO Humain */}
          <div className="nexora-panel rounded-2xl border-nexora-amber/40 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber">
                  <Crown className="h-5 w-5" />
                </div>
                <div>
                  <span className="font-mono text-[11px] uppercase tracking-wider text-nexora-amber">
                    Direction humaine
                  </span>
                  <h3 className="text-base font-semibold text-white">Founder &amp; CEO ({userEmail})</h3>
                </div>
              </div>
              <span className="rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-3 py-1 font-mono text-xs text-nexora-emerald">
                Autorité de validation finale
              </span>
            </div>
          </div>

          {/* Niveau 2 : Awa — Direction transversale (management) */}
          {managementDept ? (
            <div
              className="nexora-panel rounded-2xl p-5"
              style={{ borderLeftWidth: "4px", borderLeftColor: managementDept.color_hex }}
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full border border-nexora-cyan/60 bg-nexora-cyan/15 px-2.5 py-0.5 font-mono text-[11px] font-medium text-nexora-cyan">
                      Direction transversale
                    </span>
                    <span className="font-mono text-xs text-nexora-muted">
                      Département `{managementDept.slug}`
                    </span>
                  </div>
                  <h3 className="text-lg font-semibold text-white">
                    {awaAgent ? `${awaAgent.display_name} — ${awaAgent.role_title}` : managementDept.name}
                  </h3>
                  <p className="text-sm text-nexora-muted">{awaAgent?.mission ?? managementDept.mission}</p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href={`/departments/${managementDept.id}`}
                    className="rounded-xl border border-nexora-border bg-nexora-bg px-3 py-1.5 font-mono text-xs text-nexora-text transition hover:border-nexora-cyan"
                  >
                    Détails département
                  </Link>
                  {awaAgent ? (
                    <Link
                      href={`/agents/${awaAgent.id}`}
                      className="rounded-xl border border-nexora-cyan/40 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan transition hover:bg-nexora-cyan/20"
                    >
                      Fiche Awa
                    </Link>
                  ) : null}
                </div>
              </div>
            </div>
          ) : null}

          {/* Niveau 3 : 4 Départements opérationnels + Responsables + 18 Spécialistes */}
          <div className="grid gap-4 md:grid-cols-2">
            {visibleOperationalDepts.map((dept, idx) => {
              const deptLead = leads.find((a) => a.department_slug === dept.slug);
              const deptSpecialists = specialists.filter((s) => s.department_slug === dept.slug);

              return (
                <motion.section
                  key={dept.id}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.2, delay: idx * 0.04 }}
                  className="nexora-panel flex flex-col justify-between rounded-2xl p-5"
                  style={{ borderTopWidth: "3px", borderTopColor: dept.color_hex }}
                >
                  <div className="space-y-4">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <span
                          className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px]"
                          style={{
                            borderColor: `${dept.color_hex}66`,
                            color: dept.color_hex,
                          }}
                        >
                          <span
                            className="h-1.5 w-1.5 rounded-full"
                            style={{ backgroundColor: dept.color_hex }}
                          />
                          Département opérationnel
                        </span>
                        <h3 className="mt-2 text-lg font-semibold text-white">{dept.name}</h3>
                        <p className="mt-1 text-xs text-nexora-muted">{dept.mission}</p>
                      </div>

                      <Link
                        href={`/departments/${dept.id}`}
                        className="shrink-0 rounded-xl border border-nexora-border bg-nexora-bg px-3 py-1.5 font-mono text-xs text-nexora-text transition hover:border-white/40"
                      >
                        Gérer
                      </Link>
                    </div>

                    {deptLead ? (
                      <div className="rounded-xl border border-nexora-border bg-nexora-bg/70 p-3.5">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                              Responsable Phase 1 · rattaché à Awa
                            </p>
                            <p className="mt-1 text-sm font-semibold text-white">
                              {deptLead.display_name} — {deptLead.role_title}
                            </p>
                          </div>
                          <span className="rounded-full border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-cyan">
                            {deptLead.status} · non exécutable
                          </span>
                        </div>
                        <div className="mt-2.5 flex justify-end">
                          <Link
                            href={`/agents/${deptLead.id}`}
                            className="font-mono text-xs text-nexora-cyan hover:underline"
                          >
                            Ouvrir la fiche de {deptLead.display_name} →
                          </Link>
                        </div>
                      </div>
                    ) : null}

                    {showSpecialists ? (
                      <div className="space-y-2">
                        <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                          Spécialistes Phase 2 ({deptSpecialists.length} · désactivés)
                        </p>
                        <div className="grid gap-2 sm:grid-cols-2">
                          {deptSpecialists.map((spec) => (
                            <Link
                              key={spec.id}
                              href={`/agents/${spec.id}`}
                              className="flex items-center justify-between rounded-xl border border-nexora-border/70 bg-nexora-bg/40 px-3 py-2 text-xs transition hover:border-nexora-border"
                            >
                              <span className="truncate text-nexora-text">{spec.display_name}</span>
                              <span className="ml-2 shrink-0 rounded-full border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-muted">
                                {spec.status}
                              </span>
                            </Link>
                          ))}
                        </div>
                      </div>
                    ) : null}
                  </div>
                </motion.section>
              );
            })}
          </div>
        </section>

        {/* Suivi opérationnel réel des missions + Point d'entrée Awa */}
        <section className="grid gap-4 md:grid-cols-2">
          <div className="nexora-panel rounded-2xl p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                <ClipboardList className="h-4 w-4" />
                Suivi opérationnel des missions (réel)
              </h2>
              <Link href="/missions" className="font-mono text-xs text-nexora-cyan hover:underline">
                Centre de missions →
              </Link>
            </div>
            {missionsSummary ? (
              <div className="grid grid-cols-5 gap-2 text-center font-mono">
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-2">
                  <p className="text-[10px] text-nexora-muted">En attente</p>
                  <p className="mt-1 text-base font-semibold text-white">
                    {(missionsSummary.counts_by_status.planned ?? 0) +
                      (missionsSummary.counts_by_status.queued ?? 0) +
                      (missionsSummary.counts_by_status.awaiting_approval ?? 0)}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-2">
                  <p className="text-[10px] text-nexora-muted">En cours</p>
                  <p className="mt-1 text-base font-semibold text-nexora-cyan">
                    {(missionsSummary.counts_by_status.running ?? 0) +
                      (missionsSummary.counts_by_status.review ?? 0)}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-2">
                  <p className="text-[10px] text-nexora-muted">Terminées</p>
                  <p className="mt-1 text-base font-semibold text-nexora-emerald">
                    {missionsSummary.counts_by_status.completed ?? 0}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-2">
                  <p className="text-[10px] text-nexora-muted">Bloquées</p>
                  <p className="mt-1 text-base font-semibold text-nexora-amber">
                    {missionsSummary.counts_by_status.blocked ?? 0}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-2">
                  <p className="text-[10px] text-nexora-muted">Échouées</p>
                  <p className="mt-1 text-base font-semibold text-nexora-pink">
                    {missionsSummary.counts_by_status.failed ?? 0}
                  </p>
                </div>
              </div>
            ) : (
              <p className="text-sm text-nexora-muted">Chargement des indicateurs missions...</p>
            )}
          </div>

          <div className="nexora-panel rounded-2xl p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                <MessageSquareCode className="h-4 w-4" />
                Secrétariat Général · Awa
              </h2>
              <ShieldCheck className="h-4 w-4 text-nexora-emerald" />
            </div>
            <p className="text-sm text-nexora-muted">
              Soumettez vos demandes en langage naturel à Awa pour structurer des plans, créer des missions et déléguer aux responsables.
            </p>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <Link
                href="/awa"
                className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3.5 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25"
              >
                Ouvrir le bureau d&apos;Awa →
              </Link>
              <span className="flex items-center gap-1.5 font-mono text-[11px] text-nexora-amber">
                <ShieldAlert className="h-3.5 w-3.5" />
                AI Gateway prévu en Phase 4
              </span>
            </div>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
