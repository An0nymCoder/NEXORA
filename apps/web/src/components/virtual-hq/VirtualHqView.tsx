"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Box,
  Layers,
  Lock,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  X,
} from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { VirtualHqFloorplan2D } from "@/components/virtual-hq/VirtualHqFloorplan2D";
import { VirtualHqInspector } from "@/components/virtual-hq/VirtualHqInspector";
import {
  VISUAL_STATE_META,
  VISUAL_STATE_ORDER,
} from "@/components/virtual-hq/visualStateConfig";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  EventEnvelope,
  VirtualAgentDetailResponse,
  VirtualAgentVisualState,
  VirtualOfficeActivityResponse,
  VirtualOfficeOverview,
} from "@/lib/types";

const VirtualHqScene3D = dynamic(
  () => import("@/components/virtual-hq/VirtualHqScene3D").then((m) => m.VirtualHqScene3D),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-[480px] items-center justify-center rounded-2xl border border-nexora-border bg-[#070b14] font-mono text-xs text-nexora-muted">
        Chargement de la scène 3D...
      </div>
    ),
  },
);

interface VirtualHqViewProps {
  userEmail: string;
}

export function VirtualHqView({ userEmail }: VirtualHqViewProps) {
  const router = useRouter();
  const [overview, setOverview] = useState<VirtualOfficeOverview | null>(null);
  const [activity, setActivity] = useState<VirtualOfficeActivityResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activityError, setActivityError] = useState<string | null>(null);
  const [agentError, setAgentError] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<"3d" | "2d">("3d");
  const [webglUnavailable, setWebglUnavailable] = useState(false);
  const [selectedFloor, setSelectedFloor] = useState<number | "all">("all");
  const [selectedSpaceId, setSelectedSpaceId] = useState<string | null>(null);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [selectedAgentDetail, setSelectedAgentDetail] =
    useState<VirtualAgentDetailResponse | null>(null);
  const [loadingAgent, setLoadingAgent] = useState(false);
  const [resetCounter, setResetCounter] = useState(0);

  const [searchQuery, setSearchQuery] = useState("");
  const [stateFilter, setStateFilter] = useState<VirtualAgentVisualState | "all">("all");
  const [deptFilter, setDeptFilter] = useState<string>("all");

  const hasLoadedRef = useRef(false);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const agentReqSeqRef = useRef(0);
  const agentAbortRef = useRef<AbortController | null>(null);

  const loadData = useCallback(
    async (background = false) => {
      if (background && hasLoadedRef.current) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError(null);
      setActivityError(null);

      try {
        const [ov, actOutcome] = await Promise.all([
          apiRequest<VirtualOfficeOverview>("/api/virtual-office/overview"),
          apiRequest<VirtualOfficeActivityResponse>("/api/virtual-office/activity").then(
            (data) => ({ ok: true as const, data }),
            (err: unknown) => ({ ok: false as const, error: err }),
          ),
        ]);
        setOverview(ov);
        hasLoadedRef.current = true;
        if (actOutcome.ok) {
          setActivity(actOutcome.data);
        } else {
          const err = actOutcome.error;
          setActivityError(
            err instanceof ApiError
              ? err.message
              : "Impossible de charger le flux d'activité des salles.",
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
            : "Impossible de charger le siège virtuel NEXORA.",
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
      agentAbortRef.current?.abort();
    };
  }, [loadData]);

  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setViewMode("2d");
    }
  }, []);

  const handleSelectAgent = useCallback(
    async (agentId: string) => {
      agentAbortRef.current?.abort();
      const controller = new AbortController();
      agentAbortRef.current = controller;
      const seq = ++agentReqSeqRef.current;

      setSelectedAgentId(agentId);
      setAgentError(null);
      setLoadingAgent(true);

      try {
        const detail = await apiRequest<VirtualAgentDetailResponse>(
          `/api/virtual-office/agents/${agentId}`,
          { signal: controller.signal },
        );
        if (seq !== agentReqSeqRef.current) return;
        setSelectedAgentDetail(detail);
        if (detail.agent.assigned_room_id) {
          setSelectedSpaceId((prev) => prev ?? detail.agent.assigned_room_id);
        }
      } catch (err) {
        if (seq !== agentReqSeqRef.current) return;
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        if (err instanceof Error && err.name === "AbortError") return;
        setSelectedAgentDetail(null);
        setAgentError(
          err instanceof ApiError
            ? err.message
            : "Impossible de charger la fiche de cet agent.",
        );
      } finally {
        if (seq === agentReqSeqRef.current) {
          setLoadingAgent(false);
        }
      }
    },
    [router],
  );

  const handleSelectSpace = useCallback((spaceId: string) => {
    agentAbortRef.current?.abort();
    agentReqSeqRef.current += 1;
    setSelectedAgentId(null);
    setSelectedAgentDetail(null);
    setAgentError(null);
    setSelectedSpaceId(spaceId);
  }, []);

  const handleResetView = useCallback(() => {
    agentAbortRef.current?.abort();
    agentReqSeqRef.current += 1;
    setSelectedFloor("all");
    setSelectedSpaceId(null);
    setSelectedAgentId(null);
    setSelectedAgentDetail(null);
    setAgentError(null);
    setSearchQuery("");
    setStateFilter("all");
    setDeptFilter("all");
    setResetCounter((c) => c + 1);
  }, []);

  const handleSseEvent = useCallback(
    (ev: EventEnvelope) => {
      if (
        ev.type.startsWith("mission.") ||
        ev.type.startsWith("agent.") ||
        ev.type.startsWith("collaboration.") ||
        ev.type.startsWith("governance.") ||
        ev.type.startsWith("workflow.") ||
        ev.type.startsWith("awa.")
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

  const handleWebGLUnavailable = useCallback(() => {
    setWebglUnavailable(true);
    setViewMode("2d");
  }, []);

  const filteredAgents = useMemo(() => {
    if (!overview) return [];
    const q = searchQuery.trim().toLowerCase();
    return overview.agents.filter((ag) => {
      if (stateFilter !== "all" && ag.visual_state !== stateFilter) return false;
      if (deptFilter !== "all" && ag.department_slug !== deptFilter) return false;
      if (q) {
        const hay = `${ag.display_name} ${ag.role_title} ${ag.department_name} ${ag.slug}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [overview, searchQuery, stateFilter, deptFilter]);

  const filteredSpaces = useMemo(() => {
    if (!overview) return [];
    const q = searchQuery.trim().toLowerCase();
    return overview.spaces.filter((sp) => {
      if (deptFilter !== "all" && sp.department_slug && sp.department_slug !== deptFilter) {
        return false;
      }
      if (q) {
        const matchesSpace = `${sp.name} ${sp.description}`.toLowerCase().includes(q);
        const matchesAgent = filteredAgents.some((ag) => ag.assigned_room_id === sp.id);
        return matchesSpace || matchesAgent;
      }
      return true;
    });
  }, [overview, deptFilter, searchQuery, filteredAgents]);

  const executionLocked = overview?.phase6_execution_locked !== false;

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnectSse}>
      <div className="space-y-5">
        {/* En-tête */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Campus Exécutif · Siège Virtuel
            </p>
            <h1 className="mt-1 text-2xl font-semibold text-white">
              Siège Virtuel NEXORA — Visualisation &amp; Commandement
            </h1>
            <p className="mt-1 text-sm text-nexora-muted">
              Architecture multi-étages synchronisée en temps réel avec vos équipes et missions.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {overview ? (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-xs ${
                  executionLocked
                    ? "border-nexora-amber/40 bg-nexora-amber/10 text-nexora-amber"
                    : "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald"
                }`}
              >
                {executionLocked ? (
                  <Lock className="h-3.5 w-3.5" />
                ) : (
                  <ShieldCheck className="h-3.5 w-3.5" />
                )}
                {executionLocked ? "Exécution réelle verrouillée" : "Exécution autorisée"}
              </span>
            ) : null}
            <button
              type="button"
              onClick={() => void loadData(true)}
              disabled={loading || refreshing}
              className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-panel px-3 py-1.5 font-mono text-xs text-white hover:border-nexora-cyan/60 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading || refreshing ? "animate-spin" : ""}`}
              />
              Actualiser
            </button>
          </div>
        </div>

        {/* Barre d'outils : mode 3D/2D, étages, vue générale */}
        <div className="nexora-panel space-y-3 rounded-2xl p-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  if (!webglUnavailable) setViewMode("3d");
                }}
                disabled={webglUnavailable}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 font-mono text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                  viewMode === "3d"
                    ? "border-nexora-cyan bg-nexora-cyan/15 text-nexora-cyan"
                    : "border-nexora-border bg-nexora-bg/50 text-nexora-muted hover:text-white"
                } disabled:opacity-40`}
              >
                <Box className="h-3.5 w-3.5" />
                Vue 3D
              </button>
              <button
                type="button"
                onClick={() => setViewMode("2d")}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 font-mono text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                  viewMode === "2d"
                    ? "border-nexora-violet bg-nexora-violet/15 text-nexora-violet"
                    : "border-nexora-border bg-nexora-bg/50 text-nexora-muted hover:text-white"
                }`}
              >
                <Layers className="h-3.5 w-3.5" />
                Plan 2D
              </button>
              {webglUnavailable ? (
                <span className="font-mono text-[11px] text-nexora-amber">
                  Rendu 3D indisponible — Plan 2D activé
                </span>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {(["all", 2, 1, 0] as const).map((fl) => (
                <button
                  key={String(fl)}
                  type="button"
                  onClick={() => setSelectedFloor(fl)}
                  className={`rounded-full border px-3 py-1 font-mono text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                    selectedFloor === fl
                      ? "border-nexora-cyan bg-nexora-cyan/15 text-nexora-cyan"
                      : "border-nexora-border bg-nexora-bg/50 text-nexora-muted hover:text-white"
                  }`}
                >
                  {fl === "all" ? "Tous les étages" : `Étage ${fl}`}
                </button>
              ))}
              <button
                type="button"
                onClick={handleResetView}
                className="inline-flex items-center gap-1 rounded-full border border-nexora-border bg-nexora-bg/50 px-3 py-1 font-mono text-xs text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <RotateCcw className="h-3 w-3" />
                Vue générale
              </button>
            </div>
          </div>

          {/* Recherche et filtres */}
          {overview ? (
            <div className="flex flex-wrap items-center gap-2 border-t border-nexora-border/70 pt-3">
              <div className="relative min-w-[200px] flex-1">
                <Search className="pointer-events-none absolute left-3 top-2 h-3.5 w-3.5 text-nexora-muted" />
                <input
                  type="text"
                  aria-label="Rechercher un agent ou une salle"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Rechercher un agent, un rôle ou une salle..."
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] py-1.5 pl-8 pr-8 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
                {searchQuery ? (
                  <button
                    type="button"
                    aria-label="Effacer la recherche"
                    onClick={() => setSearchQuery("")}
                    className="absolute right-2.5 top-2 text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 rounded"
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
                {overview.departments.map((d) => (
                  <option key={d.id} value={d.slug}>
                    {d.name}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filtrer par état visuel"
                value={stateFilter}
                onChange={(e) =>
                  setStateFilter(e.target.value as VirtualAgentVisualState | "all")
                }
                className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <option value="all">Tous les états ({overview.agents.length})</option>
                {VISUAL_STATE_ORDER.map((st) => (
                  <option key={st} value={st}>
                    {VISUAL_STATE_META[st].label} ({overview.counts_by_visual_state[st] ?? 0})
                  </option>
                ))}
              </select>
            </div>
          ) : null}
        </div>

        {error ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 font-mono text-xs text-nexora-pink"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {activityError ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-2xl border border-nexora-amber/50 bg-nexora-amber/10 p-3 font-mono text-xs text-nexora-amber"
          >
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>Flux d&apos;activité partiellement indisponible : {activityError}</span>
          </div>
        ) : null}

        {agentError ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-3 font-mono text-xs text-nexora-pink"
          >
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{agentError}</span>
          </div>
        ) : null}

        {overview ? (
          <>
            {/* Légende interactive des 10 états visuels */}
            <div
              className="flex flex-wrap items-center gap-1.5"
              aria-label="Légende des états d'équipe"
            >
              <button
                type="button"
                onClick={() => setStateFilter("all")}
                className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                  stateFilter === "all"
                    ? "border-white/50 bg-white/10 text-white"
                    : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
                }`}
              >
                Tous ({overview.agents.length})
              </button>
              {VISUAL_STATE_ORDER.map((st) => {
                const meta = VISUAL_STATE_META[st];
                const count = overview.counts_by_visual_state[st] ?? 0;
                const active = stateFilter === st;
                return (
                  <button
                    key={st}
                    type="button"
                    onClick={() => setStateFilter(active ? "all" : st)}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                      active
                        ? "ring-1 ring-white/70 " + meta.badgeClass
                        : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
                    }`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} />
                    {meta.label}
                    {count > 0 ? <span className="opacity-80">({count})</span> : null}
                  </button>
                );
              })}
            </div>

            {/* Accès rapide aux salles */}
            <div className="flex flex-wrap gap-1.5">
              {filteredSpaces.map((sp) => (
                <button
                  key={sp.id}
                  type="button"
                  onClick={() => handleSelectSpace(sp.id)}
                  className={`rounded-lg border px-2.5 py-1 font-mono text-[11px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                    selectedSpaceId === sp.id
                      ? "border-nexora-cyan bg-nexora-cyan/15 text-white"
                      : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
                  }`}
                >
                  {sp.name}
                </button>
              ))}
            </div>

            {/* Scène 3D interactive ou Plan architectural 2D */}
            {viewMode === "3d" && !webglUnavailable ? (
              <VirtualHqScene3D
                spaces={filteredSpaces}
                agents={filteredAgents}
                selectedFloor={selectedFloor}
                selectedSpaceId={selectedSpaceId}
                selectedAgentId={selectedAgentId}
                resetCounter={resetCounter}
                onSelectSpace={handleSelectSpace}
                onSelectAgent={(id) => void handleSelectAgent(id)}
                onWebGLUnavailable={handleWebGLUnavailable}
              />
            ) : (
              <VirtualHqFloorplan2D
                spaces={filteredSpaces}
                agents={filteredAgents}
                meetingRooms={overview.meeting_rooms}
                selectedFloor={selectedFloor}
                selectedSpaceId={selectedSpaceId}
                selectedAgentId={selectedAgentId}
                onSelectSpace={handleSelectSpace}
                onSelectAgent={(id) => void handleSelectAgent(id)}
              />
            )}

            {/* Inspecteur contextuel */}
            <VirtualHqInspector
              overview={overview}
              activity={activity}
              selectedSpaceId={selectedSpaceId}
              selectedAgentDetail={selectedAgentDetail}
              loadingAgent={loadingAgent}
              onSelectAgent={(id) => void handleSelectAgent(id)}
              onClearAgent={() => {
                agentAbortRef.current?.abort();
                agentReqSeqRef.current += 1;
                setSelectedAgentId(null);
                setSelectedAgentDetail(null);
                setAgentError(null);
              }}
            />
          </>
        ) : loading ? (
          <div className="nexora-panel rounded-2xl p-8 text-center font-mono text-xs text-nexora-muted">
            Chargement du siège virtuel...
          </div>
        ) : null}
      </div>
    </AppShell>
  );
}
