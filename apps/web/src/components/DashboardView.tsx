"use client";

import { motion } from "framer-motion";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Bot,
  Box,
  Building2,
  ChevronRight,
  ClipboardList,
  Coins,
  Crown,
  GitBranch,
  Lock,
  MessageSquareCode,
  Network,
  RefreshCw,
  Scale,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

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

function formatEventLabel(type: string): string {
  const map: Record<string, string> = {
    "organization.updated": "Organisation mise à jour",
    "department.updated": "Département mis à jour",
    "agent.updated": "Fiche agent actualisée",
    "agent.status_changed": "Statut d'agent modifié",
    "system.health_changed": "Santé système mise à jour",
    "mission.created": "Nouvelle mission créée",
    "mission.updated": "Mission mise à jour",
    "mission.status_changed": "Statut de mission modifié",
    "mission.delegated": "Mission déléguée",
    "mission.cancelled": "Mission annulée",
    "governance.approval_required": "Approbation CEO requise",
    "governance.approved": "Décision approuvée",
    "governance.rejected": "Décision refusée",
  };
  return map[type] ?? type.replace(/[._]/g, " ");
}

export function DashboardView({ userEmail }: DashboardViewProps) {
  const router = useRouter();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [overview, setOverview] = useState<OrganizationOverviewResponse | null>(null);
  const [missionsSummary, setMissionsSummary] = useState<MissionListResponse | null>(null);
  const [missionsError, setMissionsError] = useState<string | null>(null);
  const [selectedDept, setSelectedDept] = useState<string>("all");
  const [showSpecialists, setShowSpecialists] = useState(true);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastLiveEvent, setLastLiveEvent] = useState<EventEnvelope | null>(null);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hasLoadedOnceRef = useRef(false);

  const loadData = useCallback(
    async (background = false) => {
      if (background && hasLoadedOnceRef.current) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      setMissionsError(null);

      try {
        const [healthResult, overviewResult, missionsOutcome] = await Promise.all([
          apiRequest<HealthResponse>("/api/health").catch((err) => {
            if (err instanceof ApiError && err.status === 503) {
              return {
                status: "degraded",
                service: "NEXORA",
                environment: "production",
                dependencies: {
                  postgresql: { status: "down", latency_ms: null, detail: err.message },
                  redis: { status: "down", latency_ms: null, detail: err.message },
                },
              } satisfies HealthResponse;
            }
            throw err;
          }),
          apiRequest<OrganizationOverviewResponse>("/api/organization/overview"),
          apiRequest<MissionListResponse>("/api/missions").then(
            (data) => ({ ok: true as const, data }),
            (err: unknown) => ({
              ok: false as const,
              error: err,
            }),
          ),
        ]);

        setHealth(healthResult);
        setOverview(overviewResult);
        hasLoadedOnceRef.current = true;

        if (missionsOutcome.ok) {
          setMissionsSummary(missionsOutcome.data);
          setMissionsError(null);
        } else {
          const err = missionsOutcome.error;
          if (err instanceof ApiError && err.status === 401) {
            router.push("/login");
            router.refresh();
            return;
          }
          setMissionsError(
            err instanceof ApiError
              ? err.message
              : "Impossible de charger les indicateurs de missions.",
          );
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        setError(
          err instanceof ApiError
            ? err.message
            : "Erreur lors du chargement du tableau de bord.",
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [router],
  );

  useEffect(() => {
    void loadData(false);
    return () => {
      if (debounceTimerRef.current) {
        clearTimeout(debounceTimerRef.current);
      }
    };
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
        event.type === "mission.delegated" ||
        event.type === "mission.cancelled" ||
        event.type.startsWith("governance.")
      ) {
        if (debounceTimerRef.current) {
          clearTimeout(debounceTimerRef.current);
        }
        debounceTimerRef.current = setTimeout(() => {
          void loadData(true);
        }, 300);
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

  const totalAgents = leads.length + specialists.length;
  const activeAgentsCount =
    leads.filter((a) => a.is_enabled).length + specialists.filter((s) => s.is_enabled).length;

  const countsByStatus = missionsSummary?.counts_by_status ?? {};
  const activeMissionsCount =
    (countsByStatus.running ?? 0) +
    (countsByStatus.review ?? 0) +
    (countsByStatus.queued ?? 0) +
    (countsByStatus.planned ?? 0);
  const pendingMissionsCount =
    (countsByStatus.awaiting_approval ?? 0) + (countsByStatus.draft ?? 0);
  const completedMissionsCount = countsByStatus.completed ?? 0;
  const blockedMissionsCount = countsByStatus.blocked ?? 0;
  const failedMissionsCount = countsByStatus.failed ?? 0;
  const pendingApprovalsCount =
    overview?.pending_approvals_count ?? countsByStatus.awaiting_approval ?? 0;

  const visibleOperationalDepts =
    selectedDept === "all"
      ? operationalDepts
      : operationalDepts.filter((d) => d.slug === selectedDept);

  const isHealthy = health?.status === "healthy";
  const dbUp = health?.dependencies.postgresql?.status === "up";
  const cacheUp = health?.dependencies.redis?.status === "up";

  const quickActions = [
    {
      href: "/awa",
      label: "Commander Awa",
      icon: MessageSquareCode,
      className:
        "border-nexora-cyan/60 bg-nexora-cyan/15 text-nexora-cyan hover:bg-nexora-cyan/25",
    },
    {
      href: "/virtual-hq",
      label: "Siège Virtuel",
      icon: Box,
      className:
        "border-nexora-violet/60 bg-nexora-violet/15 text-nexora-violet hover:bg-nexora-violet/25",
    },
    {
      href: "/governance",
      label: "Gouvernance",
      icon: Scale,
      className:
        "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber hover:bg-nexora-amber/20",
    },
    {
      href: "/execution",
      label: "Exécution",
      icon: Terminal,
      className:
        "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald hover:bg-nexora-emerald/20",
    },
    {
      href: "/finops",
      label: "Budget FinOps",
      icon: Coins,
      className: "border-nexora-border bg-nexora-panel text-white hover:border-nexora-cyan/50",
    },
  ];

  const shortcutCards = [
    {
      href: "/virtual-hq",
      title: "Siège Virtuel",
      description: "Visualisez vos équipes, salles de réunion et départements en 3D ou plan 2D.",
      icon: Box,
      tone: "text-nexora-cyan",
    },
    {
      href: "/governance",
      title: "Gouvernance CEO",
      description: "Validez les demandes sensibles et gardez le contrôle souverain sur l'entreprise.",
      icon: Scale,
      tone: "text-nexora-amber",
    },
    {
      href: "/collaboration",
      title: "Collaboration",
      description: "Suivez les échanges inter-équipes et les demandes de coopération active.",
      icon: Network,
      tone: "text-nexora-violet",
    },
    {
      href: "/workflows",
      title: "Workflows",
      description: "Pilotez l'enchaînement des étapes par vagues et leurs dépendances.",
      icon: GitBranch,
      tone: "text-nexora-emerald",
    },
    {
      href: "/execution",
      title: "Console d'exécution",
      description: "Préparez les plans approuvés et suivez l'avancement des livrables.",
      icon: Terminal,
      tone: "text-sky-300",
    },
    {
      href: "/finops",
      title: "Budget & FinOps",
      description: "Maîtrisez la consommation mensuelle et les plafonds budgétaires IA.",
      icon: Coins,
      tone: "text-nexora-emerald",
    },
  ];

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnectSse}>
      <div className="space-y-6">
        {/* Hero exécutif */}
        <section className="nexora-panel rounded-2xl p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-2xl">
              <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
                Cockpit Exécutif · Direction Générale
              </p>
              <h1 className="mt-1.5 text-2xl font-semibold text-white sm:text-3xl">
                {overview?.organization?.name ?? "NEXORA"} — Pilotage de la startup
              </h1>
              <p className="mt-1.5 text-sm text-nexora-muted">
                {overview?.organization?.vision ??
                  "Supervision unifiée des opérations, décisions stratégiques et équipes IA."}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Link
                href="/organization"
                className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-bg/60 px-3.5 py-2 font-mono text-xs text-nexora-text transition hover:border-nexora-violet/60 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Organisation
                <ChevronRight className="h-3.5 w-3.5" />
              </Link>
              <button
                type="button"
                onClick={() => void loadData(true)}
                disabled={loading || refreshing}
                className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-3.5 py-2 font-mono text-xs text-nexora-text transition hover:border-nexora-cyan/60 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${loading || refreshing ? "animate-spin" : ""}`}
                />
                Actualiser
              </button>
            </div>
          </div>

          <div className="mt-5 flex flex-wrap gap-2">
            {quickActions.map((action) => {
              const Icon = action.icon;
              return (
                <Link
                  key={action.href}
                  href={action.href}
                  className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 font-mono text-xs font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${action.className}`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {action.label}
                </Link>
              );
            })}
          </div>
        </section>

        {lastLiveEvent ? (
          <div
            role="status"
            className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-nexora-cyan/30 bg-nexora-cyan/5 px-4 py-2 font-mono text-xs text-nexora-cyan"
          >
            <span>
              Mise à jour en direct : {formatEventLabel(lastLiveEvent.type)}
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

        {missionsError ? (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-2xl border border-nexora-amber/50 bg-nexora-amber/10 p-4 text-sm text-nexora-amber"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>Indicateurs missions indisponibles : {missionsError}</span>
          </div>
        ) : null}

        {/* KPIs exécutifs */}
        <section aria-label="Indicateurs clés" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="nexora-panel rounded-2xl p-4">
            <div className="flex items-center justify-between font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <span>Missions actives</span>
              <ClipboardList className="h-4 w-4 text-nexora-cyan" />
            </div>
            <p className="mt-2 font-mono text-2xl font-semibold text-white">
              {missionsSummary ? activeMissionsCount : overview?.active_missions_count ?? "—"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              En attente : {missionsSummary ? pendingMissionsCount : "—"}
            </p>
          </div>

          <Link
            href="/governance"
            className="nexora-panel rounded-2xl p-4 transition hover:border-nexora-amber/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <div className="flex items-center justify-between font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <span>Approbations CEO</span>
              <Scale className="h-4 w-4 text-nexora-amber" />
            </div>
            <p className="mt-2 font-mono text-2xl font-semibold text-nexora-amber">
              {overview || missionsSummary ? pendingApprovalsCount : "—"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              Décisions en attente de validation
            </p>
          </Link>

          <Link
            href="/organization"
            className="nexora-panel rounded-2xl p-4 transition hover:border-nexora-violet/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <div className="flex items-center justify-between font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <span>Équipe active</span>
              <Bot className="h-4 w-4 text-nexora-violet" />
            </div>
            <p className="mt-2 font-mono text-2xl font-semibold text-white">
              {overview ? `${activeAgentsCount} / ${totalAgents}` : "—"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              {overview
                ? `${leads.length} responsable(s) · ${specialists.length} spécialiste(s)`
                : "Chargement de l'effectif..."}
            </p>
          </Link>

          <Link
            href="/missions"
            className="nexora-panel rounded-2xl p-4 transition hover:border-nexora-emerald/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <div className="flex items-center justify-between font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <span>Missions terminées</span>
              <ShieldCheck className="h-4 w-4 text-nexora-emerald" />
            </div>
            <p className="mt-2 font-mono text-2xl font-semibold text-nexora-emerald">
              {missionsSummary ? completedMissionsCount : "—"}
            </p>
            <p className="mt-1 font-mono text-xs text-nexora-muted">
              {missionsSummary
                ? `Bloquées : ${blockedMissionsCount} · Échouées : ${failedMissionsCount}`
                : "—"}
            </p>
          </Link>
        </section>

        {/* Suivi missions (responsive 5 cols) + Secrétariat Général */}
        <section className="grid gap-4 lg:grid-cols-3">
          <div className="nexora-panel space-y-3 rounded-2xl p-5 lg:col-span-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                <ClipboardList className="h-4 w-4" />
                Portefeuille des missions
              </h2>
              <Link
                href="/missions"
                className="font-mono text-xs text-nexora-cyan hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Centre de missions →
              </Link>
            </div>

            {missionsSummary ? (
              <div className="grid grid-cols-1 gap-2.5 text-center font-mono sm:grid-cols-2 lg:grid-cols-5">
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
                  <p className="text-[11px] text-nexora-muted">En attente</p>
                  <p className="mt-1 text-lg font-semibold text-white">
                    {(countsByStatus.planned ?? 0) +
                      (countsByStatus.queued ?? 0) +
                      (countsByStatus.awaiting_approval ?? 0) +
                      (countsByStatus.draft ?? 0)}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
                  <p className="text-[11px] text-nexora-muted">En cours</p>
                  <p className="mt-1 text-lg font-semibold text-nexora-cyan">
                    {(countsByStatus.running ?? 0) + (countsByStatus.review ?? 0)}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
                  <p className="text-[11px] text-nexora-muted">Terminées</p>
                  <p className="mt-1 text-lg font-semibold text-nexora-emerald">
                    {completedMissionsCount}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
                  <p className="text-[11px] text-nexora-muted">Bloquées</p>
                  <p className="mt-1 text-lg font-semibold text-nexora-amber">
                    {blockedMissionsCount}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
                  <p className="text-[11px] text-nexora-muted">Échouées</p>
                  <p className="mt-1 text-lg font-semibold text-nexora-pink">
                    {failedMissionsCount}
                  </p>
                </div>
              </div>
            ) : missionsError ? (
              <p className="text-sm text-nexora-amber">
                Données missions momentanément inaccessibles.
              </p>
            ) : (
              <p className="font-mono text-xs text-nexora-muted">
                Chargement des indicateurs de missions...
              </p>
            )}
          </div>

          <div className="nexora-panel flex flex-col justify-between space-y-3 rounded-2xl p-5">
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                  <MessageSquareCode className="h-4 w-4" />
                  Secrétariat Général · Awa
                </h2>
                <ShieldCheck className="h-4 w-4 text-nexora-emerald" />
              </div>
              <p className="text-sm text-nexora-muted">
                Confiez vos objectifs à Awa pour structurer des plans clairs, répartir les missions et suivre vos priorités.
              </p>
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <Link
                href="/awa"
                className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3.5 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Ouvrir Awa →
              </Link>
              <Link
                href="/awa/plans"
                className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-bg/60 px-3 py-2 font-mono text-xs text-nexora-text transition hover:border-nexora-violet/50 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Planification guidée
              </Link>
            </div>
          </div>
        </section>

        {/* Accès rapides aux espaces clés */}
        <section aria-label="Espaces de pilotage" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {shortcutCards.map((card) => {
            const Icon = card.icon;
            return (
              <Link
                key={card.href}
                href={card.href}
                className="nexora-panel group rounded-2xl p-4 transition hover:border-nexora-cyan/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <div className="flex items-center justify-between">
                  <span className={`inline-flex items-center gap-2 font-mono text-xs font-medium ${card.tone}`}>
                    <Icon className="h-4 w-4" />
                    {card.title}
                  </span>
                  <ArrowUpRight className="h-4 w-4 text-nexora-muted transition group-hover:text-white" />
                </div>
                <p className="mt-2 text-xs text-nexora-muted">{card.description}</p>
              </Link>
            );
          })}
        </section>

        {/* Organigramme hiérarchique */}
        <section aria-label="Organigramme hiérarchique" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Building2 className="h-4 w-4 text-nexora-cyan" />
              <h2 className="text-lg font-semibold text-white">
                Structure organisationnelle
              </h2>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowSpecialists((prev) => !prev)}
                className="rounded-full border border-nexora-border bg-nexora-panel px-3 py-1 font-mono text-xs text-nexora-muted transition hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                {showSpecialists
                  ? `Masquer les spécialistes (${specialists.length})`
                  : `Afficher les spécialistes (${specialists.length})`}
              </button>
              <button
                type="button"
                onClick={() => setSelectedDept("all")}
                className={`rounded-full border px-3 py-1 font-mono text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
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
                  className={`rounded-full border px-3 py-1 font-mono text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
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

          {/* Direction humaine */}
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
                  <h3 className="text-base font-semibold text-white">
                    Founder &amp; CEO ({userEmail})
                  </h3>
                </div>
              </div>
              <span className="rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-3 py-1 font-mono text-xs text-nexora-emerald">
                Autorité de validation finale
              </span>
            </div>
          </div>

          {/* Awa — Direction transversale */}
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
                      {managementDept.name}
                    </span>
                  </div>
                  <h3 className="text-lg font-semibold text-white">
                    {awaAgent
                      ? `${awaAgent.display_name} — ${awaAgent.role_title}`
                      : managementDept.name}
                  </h3>
                  <p className="text-sm text-nexora-muted">
                    {awaAgent?.mission ?? managementDept.mission}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href={`/departments/${managementDept.id}`}
                    className="rounded-xl border border-nexora-border bg-nexora-bg px-3 py-1.5 font-mono text-xs text-nexora-text transition hover:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    Détails pôle
                  </Link>
                  {awaAgent ? (
                    <Link
                      href={`/agents/${awaAgent.id}`}
                      className="rounded-xl border border-nexora-cyan/40 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan transition hover:bg-nexora-cyan/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      Fiche Awa
                    </Link>
                  ) : null}
                </div>
              </div>
            </div>
          ) : null}

          {/* Départements opérationnels */}
          <div className="grid gap-4 md:grid-cols-2">
            {visibleOperationalDepts.map((dept, idx) => {
              const deptLead = leads.find((a) => a.department_slug === dept.slug);
              const deptSpecialists = specialists.filter((s) => s.department_slug === dept.slug);
              const enabledSpecialists = deptSpecialists.filter((s) => s.is_enabled).length;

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
                        className="shrink-0 rounded-xl border border-nexora-border bg-nexora-bg px-3 py-1.5 font-mono text-xs text-nexora-text transition hover:border-white/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        Gérer
                      </Link>
                    </div>

                    {deptLead ? (
                      <div className="rounded-xl border border-nexora-border bg-nexora-bg/70 p-3.5">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                              Responsable · rattaché à Awa
                            </p>
                            <p className="mt-1 text-sm font-semibold text-white">
                              {deptLead.display_name} — {deptLead.role_title}
                            </p>
                          </div>
                          <span
                            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                              deptLead.is_enabled
                                ? "border-nexora-cyan/40 bg-nexora-cyan/10 text-nexora-cyan"
                                : "border-nexora-border text-nexora-muted"
                            }`}
                          >
                            {!deptLead.is_executable ? <Lock className="h-2.5 w-2.5" /> : null}
                            {formatAgentStatus(deptLead.status, deptLead.is_enabled)}
                          </span>
                        </div>
                        <div className="mt-2.5 flex justify-end">
                          <Link
                            href={`/agents/${deptLead.id}`}
                            className="font-mono text-xs text-nexora-cyan hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          >
                            Ouvrir la fiche de {deptLead.display_name} →
                          </Link>
                        </div>
                      </div>
                    ) : null}

                    {showSpecialists ? (
                      <div className="space-y-2">
                        <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                          Spécialistes ({enabledSpecialists} actif(s) / {deptSpecialists.length})
                        </p>
                        <div className="grid gap-2 sm:grid-cols-2">
                          {deptSpecialists.map((spec) => (
                            <Link
                              key={spec.id}
                              href={`/agents/${spec.id}`}
                              className="flex items-center justify-between rounded-xl border border-nexora-border/70 bg-nexora-bg/40 px-3 py-2 text-xs transition hover:border-nexora-border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                            >
                              <span className="truncate text-nexora-text">{spec.display_name}</span>
                              <span className="ml-2 inline-flex shrink-0 items-center gap-1 rounded-full border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-muted">
                                {!spec.is_executable ? <Lock className="h-2.5 w-2.5" /> : null}
                                {formatAgentStatus(spec.status, spec.is_enabled)}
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

        {/* Pastille compacte santé système en bas de page */}
        <footer className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-nexora-border bg-nexora-panel/70 px-4 py-3 font-mono text-xs">
          <div className="flex flex-wrap items-center gap-2.5">
            <span
              className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 ${
                health
                  ? isHealthy
                    ? "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald"
                    : "border-nexora-amber/40 bg-nexora-amber/10 text-nexora-amber"
                  : "border-nexora-border bg-nexora-bg text-nexora-muted"
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              {health
                ? isHealthy
                  ? "Plateforme opérationnelle"
                  : "Plateforme en mode dégradé"
                : loading
                  ? "Vérification des services..."
                  : "État système indisponible"}
            </span>
            <span className="text-nexora-muted">
              Base de données :{" "}
              <strong className={dbUp ? "text-nexora-emerald" : "text-nexora-pink"}>
                {dbUp ? "OK" : loading ? "..." : "HS"}
              </strong>
              {health?.dependencies.postgresql?.latency_ms != null
                ? ` (${health.dependencies.postgresql.latency_ms} ms)`
                : ""}
            </span>
            <span className="text-nexora-muted">
              Cache mémoire :{" "}
              <strong className={cacheUp ? "text-nexora-emerald" : "text-nexora-pink"}>
                {cacheUp ? "OK" : loading ? "..." : "HS"}
              </strong>
              {health?.dependencies.redis?.latency_ms != null
                ? ` (${health.dependencies.redis.latency_ms} ms)`
                : ""}
            </span>
          </div>
          <span className="text-nexora-muted">
            Flux temps réel :{" "}
            <strong
              className={
                sseStatus === "connected"
                  ? "text-nexora-emerald"
                  : sseStatus === "reconnecting"
                    ? "text-nexora-amber"
                    : "text-nexora-pink"
              }
            >
              {sseStatus === "connected"
                ? "Actif"
                : sseStatus === "reconnecting"
                  ? "Reconnexion"
                  : "Interrompu"}
            </strong>
          </span>
        </footer>
      </div>
    </AppShell>
  );
}
