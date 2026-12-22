"use client";

import { LogOut, Send, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  VirtualAgentMessageItem,
  VirtualAgentRepresentation,
  VirtualAgentThreadResponse,
  VirtualOfficeOverview,
} from "@/lib/types";

interface NexoraBureauViewProps {
  userEmail: string;
}

interface BureauSlot {
  slug: string;
  fallbackName: string;
  shortLabel: string;
  fallbackRole: string;
  fallbackMission: string;
  color: string;
  x: number;
  y: number;
  isLead: boolean;
  isAwa: boolean;
  hasDesk: boolean;
  phase: 1 | 2;
  deptKey: string;
}

interface DepartmentPad {
  key: string;
  label: string;
  color: string;
  origin: [number, number];
}

const W = 34;
const H = 17;
const CX = 500;
const CY = 100;

function iso(x: number, y: number): [number, number] {
  return [CX + (x - y) * W, CY + (x + y) * H];
}

function pts(coords: Array<[number, number]>): string {
  return coords.map(([x, y]) => `${x},${y}`).join(" ");
}

const S4: Array<[number, number]> = [
  [1, 4],
  [4, 1],
  [3.2, 5.4],
  [5.4, 3.2],
];

const S6: Array<[number, number]> = [
  [0.8, 3.2],
  [3.2, 0.8],
  [1.2, 5],
  [5, 1.2],
  [3.4, 5],
  [5, 3.4],
];

const DEPARTMENTS: DepartmentPad[] = [
  { key: "development", label: "Development", color: "#8b7cf6", origin: [0, 8] },
  { key: "audiovisual", label: "Audiovisuel", color: "#ff5fa2", origin: [8, 0] },
  { key: "social-media", label: "Social Media", color: "#ffb347", origin: [0, 0] },
  { key: "opportunities", label: "Opportunities", color: "#3ddc97", origin: [8, 8] },
];

const BUREAU_SLOTS: BureauSlot[] = [
  // Development (Moussa + 4)
  {
    slug: "moussa",
    fallbackName: "Moussa",
    shortLabel: "Moussa — CTO",
    fallbackRole: "CTO · Development Lead",
    fallbackMission:
      "Cadre chaque projet web ou mobile : architecture, découpage en lots, revues, tests et livraison.",
    color: "#8b7cf6",
    x: 2,
    y: 10,
    isLead: true,
    isAwa: false,
    hasDesk: false,
    phase: 1,
    deptKey: "development",
  },
  ...(
    [
      ["software-analyst", "Software Analyst", "Analyst", "Recueille les besoins, rédige spécifications, user stories et critères d'acceptation."],
      ["ui-ux-designer", "UI/UX Designer", "UI/UX", "Conçoit parcours, maquettes, prototypes et design systems."],
      ["software-developer", "Software Developer", "Developer", "Développe frontend, backend, API et intégrations."],
      ["qa-engineer", "QA Engineer", "QA", "Exécute les tests fonctionnels, API et de régression avant toute livraison."],
    ] as const
  ).map(([slug, name, sh, mission], idx) => ({
    slug,
    fallbackName: name,
    shortLabel: sh,
    fallbackRole: `${name} · Development`,
    fallbackMission: mission,
    color: "#8b7cf6",
    x: S4[idx][0],
    y: 8 + S4[idx][1],
    isLead: false,
    isAwa: false,
    hasDesk: true,
    phase: 2 as const,
    deptKey: "development",
  })),
  // Audiovisuel (Fatou + 6)
  {
    slug: "fatou",
    fallbackName: "Fatou",
    shortLabel: "Fatou — Head of Audiovisual",
    fallbackRole: "Head of Audiovisual Production",
    fallbackMission:
      "Définit le plan de production, répartit les tâches et contrôle la qualité avant livraison.",
    color: "#ff5fa2",
    x: 10,
    y: 2,
    isLead: true,
    isAwa: false,
    hasDesk: false,
    phase: 1,
    deptKey: "audiovisual",
  },
  ...(
    [
      ["creative-director", "Creative Director", "Creative Dir.", "Concept, direction artistique, storytelling et identité visuelle."],
      ["scriptwriter", "Scriptwriter", "Scriptwriter", "Scripts, hooks, narrations et structure des vidéos."],
      ["video-researcher", "Video Researcher", "Researcher", "Recherche documentaire, références et vérification des infos."],
      ["video-editor", "Video Editor", "Editor", "Montage, rythme, sound design, sous-titrage et étalonnage."],
      ["motion-designer", "Motion Designer", "Motion", "Animations, effets visuels et typographies animées."],
      ["thumbnail-designer", "Thumbnail & Graphic Designer", "Thumbnail", "Miniatures, couvertures et visuels publicitaires."],
    ] as const
  ).map(([slug, name, sh, mission], idx) => ({
    slug,
    fallbackName: name,
    shortLabel: sh,
    fallbackRole: `${name} · Audiovisuel`,
    fallbackMission: mission,
    color: "#ff5fa2",
    x: 8 + S6[idx][0],
    y: S6[idx][1],
    isLead: false,
    isAwa: false,
    hasDesk: true,
    phase: 2 as const,
    deptKey: "audiovisual",
  })),
  // Social Media (Aminata + 4)
  {
    slug: "aminata",
    fallbackName: "Aminata",
    shortLabel: "Aminata — Head of Social",
    fallbackRole: "Head of Social Media",
    fallbackMission:
      "Pilote la stratégie de présence, le calendrier éditorial et la cohérence de marque.",
    color: "#ffb347",
    x: 2,
    y: 2,
    isLead: true,
    isAwa: false,
    hasDesk: false,
    phase: 1,
    deptKey: "social-media",
  },
  ...(
    [
      ["social-strategist", "Social Media Strategist", "Strategist", "Objectifs, audiences, piliers de contenu et calendrier."],
      ["community-manager", "Community Manager", "Community", "Interactions, commentaires, messages et animation de communauté."],
      ["copywriter", "Content Strategist / Copywriter", "Copywriter", "Accroches, légendes, appels à l'action et textes de publication."],
      ["social-analyst", "Social Media Analyst", "Analyst", "Portée, engagement, croissance et recommandations."],
    ] as const
  ).map(([slug, name, sh, mission], idx) => ({
    slug,
    fallbackName: name,
    shortLabel: sh,
    fallbackRole: `${name} · Social Media`,
    fallbackMission: mission,
    color: "#ffb347",
    x: S4[idx][0],
    y: S4[idx][1],
    isLead: false,
    isAwa: false,
    hasDesk: true,
    phase: 2 as const,
    deptKey: "social-media",
  })),
  // Opportunities (Cheikh + 4)
  {
    slug: "cheikh",
    fallbackName: "Cheikh",
    shortLabel: "Cheikh — Head of BizDev",
    fallbackRole: "Head of Business Development",
    fallbackMission:
      "Organise la prospection, qualifie les prospects et suit le pipeline commercial.",
    color: "#3ddc97",
    x: 10,
    y: 10,
    isLead: true,
    isAwa: false,
    hasDesk: false,
    phase: 1,
    deptKey: "opportunities",
  },
  ...(
    [
      ["lead-researcher", "Lead Researcher", "Lead Research", "Identifie entreprises, décideurs et contacts potentiels."],
      ["business-analyst", "Business Analyst", "Biz Analyst", "Analyse besoins probables, adéquation à l'offre et potentiel."],
      ["linkedin-manager", "LinkedIn Manager", "LinkedIn", "Optimise le profil du fondateur, prépare publications et réseau."],
      ["outreach-specialist", "Email & Outreach Specialist", "Outreach", "Prépare e-mails de contact, relances et suivis (envoi sous validation)."],
    ] as const
  ).map(([slug, name, sh, mission], idx) => ({
    slug,
    fallbackName: name,
    shortLabel: sh,
    fallbackRole: `${name} · Opportunities`,
    fallbackMission: mission,
    color: "#3ddc97",
    x: 8 + S4[idx][0],
    y: 8 + S4[idx][1],
    isLead: false,
    isAwa: false,
    hasDesk: true,
    phase: 2 as const,
    deptKey: "opportunities",
  })),
  // Center: Awa
  {
    slug: "awa",
    fallbackName: "Awa",
    shortLabel: "Awa — Secrétaire Générale",
    fallbackRole: "Secrétaire Générale · Chief of Staff IA",
    fallbackMission:
      "Coordonne les quatre départements, consolide les bilans et prépare vos décisions.",
    color: "#4fd1ff",
    x: 7,
    y: 7,
    isLead: false,
    isAwa: true,
    hasDesk: true,
    phase: 1,
    deptKey: "management",
  },
];

const SORTED_SLOTS = [...BUREAU_SLOTS].sort((a, b) => a.x + a.y - (b.x + b.y));
const PLANT_POSITIONS: Array<[number, number]> = [
  [7, 0.9],
  [0.9, 7],
  [13.1, 7],
  [7, 13.1],
];

function RobotGraphic({
  color,
  scale,
  beam,
}: {
  color: string;
  scale: number;
  beam: boolean;
}) {
  return (
    <g className="nexora-rb" transform={`scale(${scale})`}>
      {beam ? (
        <>
          <polygon points="-7,0 7,0 16,34 -16,34" fill={color} opacity="0.18" />
          <ellipse cy="34" rx="16" ry="5" fill="none" stroke={color} strokeWidth="2" />
        </>
      ) : (
        <ellipse cy="2" rx="12" ry="4" fill="#000" opacity="0.4" />
      )}
      <line y1="-36" y2="-42" stroke={color} strokeWidth="2" />
      <circle cy="-43" r="3" fill={color} />
      <circle cx="-12" cy="-27" r="4" fill={color} />
      <circle cx="12" cy="-27" r="4" fill={color} />
      <rect x="-11" y="-36" width="22" height="18" rx="7" fill={color} />
      <rect x="-8" y="-33" width="16" height="12" rx="4" fill="#15152a" />
      <circle cx="-3.5" cy="-28" r="2.2" fill="#fff" />
      <circle cx="3.5" cy="-28" r="2.2" fill="#fff" />
      <rect x="-4" y="-24" width="8" height="1.5" rx="0.7" fill={color} />
      <rect x="-7" y="-17" width="14" height="14" rx="4" fill={color} />
    </g>
  );
}

function WallPanel({ axis }: { axis: "x" | "y" }) {
  const mapPoint = (t: number) => (axis === "x" ? iso(t, 0) : iso(0, t));
  const a = mapPoint(0);
  const b = mapPoint(14);
  const windows: string[] = [];
  for (let i = 0.4; i < 13; i += 2.2) {
    const p = mapPoint(i);
    const q = mapPoint(i + 1.5);
    windows.push(`${p[0]},${p[1] - 26} ${q[0]},${q[1] - 26} ${q[0]},${q[1] - 72} ${p[0]},${p[1] - 72}`);
  }
  return (
    <g>
      <polygon
        points={`${a[0]},${a[1]} ${b[0]},${b[1]} ${b[0]},${b[1] - 84} ${a[0]},${a[1] - 84}`}
        fill="#10112a"
        stroke="#23254a"
      />
      {windows.map((poly) => (
        <polygon key={poly} points={poly} fill="url(#nexora-wg)" opacity="0.85" />
      ))}
    </g>
  );
}

function PlantGraphic({ x, y }: { x: number; y: number }) {
  const [px, py] = iso(x, y);
  return (
    <g transform={`translate(${px},${py})`}>
      <ellipse cy="2" rx="9" ry="3" fill="#000" opacity="0.35" />
      <path
        d="M0 -6C-14 -18 -12 -34 -6 -30 -3 -22 -1 -14 0 -6M0 -6C14 -18 12 -34 6 -30 3 -22 1 -14 0 -6M0 -6C-2 -20 2 -32 0 -40 4 -30 3 -18 0 -6"
        fill="#1f9d57"
      />
      <path d="M-6 -6h12l-2 8h-8z" fill="#e8e6f2" />
    </g>
  );
}

function formatClock(): string {
  return new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

function formatMessageTime(isoDate: string): string {
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

export function NexoraBureauView({ userEmail }: NexoraBureauViewProps) {
  const router = useRouter();
  const [phase, setPhase] = useState<1 | 2>(2);
  const [clock, setClock] = useState<string>("--:--");
  const [overview, setOverview] = useState<VirtualOfficeOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  const [selectedSlot, setSelectedSlot] = useState<BureauSlot | null>(null);
  const [thread, setThread] = useState<VirtualAgentThreadResponse | null>(null);
  const [loadingThread, setLoadingThread] = useState(false);
  const [threadError, setThreadError] = useState<string | null>(null);
  const [draftMessage, setDraftMessage] = useState("");
  const [sending, setSending] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  const inputRef = useRef<HTMLInputElement | null>(null);
  const messagesBoxRef = useRef<HTMLDivElement | null>(null);

  const loadOverview = useCallback(async () => {
    try {
      const data = await apiRequest<VirtualOfficeOverview>("/api/virtual-office/overview");
      setOverview(data);
      setOverviewError(null);
    } catch (error) {
      setOverviewError(
        error instanceof ApiError ? error.message : "Impossible de charger le bureau NEXORA.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setClock(formatClock());
    const timer = setInterval(() => setClock(formatClock()), 30_000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const agentsBySlug = useMemo(() => {
    const map = new Map<string, VirtualAgentRepresentation>();
    for (const ag of overview?.agents ?? []) {
      map.set(ag.slug, ag);
    }
    return map;
  }, [overview]);

  const selectedDbAgent = selectedSlot ? agentsBySlug.get(selectedSlot.slug) ?? null : null;

  const loadAgentThread = useCallback(async (agentId: string) => {
    setLoadingThread(true);
    setThreadError(null);
    try {
      const data = await apiRequest<VirtualAgentThreadResponse>(
        `/api/virtual-office/agents/${encodeURIComponent(agentId)}/messages`,
      );
      setThread(data);
    } catch (error) {
      setThread(null);
      setThreadError(
        error instanceof ApiError
          ? error.message
          : "Impossible de charger l'historique avec cet agent.",
      );
    } finally {
      setLoadingThread(false);
    }
  }, []);

  const openAgentModal = useCallback(
    (slot: BureauSlot) => {
      setSelectedSlot(slot);
      setThread(null);
      setThreadError(null);
      setDraftMessage("");
      const dbAgent = agentsBySlug.get(slot.slug);
      if (dbAgent) {
        void loadAgentThread(dbAgent.id);
      }
      setTimeout(() => inputRef.current?.focus(), 60);
    },
    [agentsBySlug, loadAgentThread],
  );

  const closeModal = useCallback(() => {
    setSelectedSlot(null);
    setThread(null);
    setThreadError(null);
    setDraftMessage("");
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        closeModal();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [closeModal]);

  useEffect(() => {
    if (messagesBoxRef.current) {
      messagesBoxRef.current.scrollTop = messagesBoxRef.current.scrollHeight;
    }
  }, [thread?.messages.length, loadingThread]);

  const { status: liveStatus } = useNexoraEvents({
    enabled: true,
    debounceMs: 500,
    onEvent: (event) => {
      if (
        event.type.startsWith("mission.") ||
        event.type.startsWith("agent.") ||
        event.type.startsWith("governance.") ||
        event.type.startsWith("awa.") ||
        event.type === "message.sent"
      ) {
        void loadOverview();
      }
    },
  });

  const handleSendMessage = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const content = draftMessage.trim();
    if (!content || !selectedDbAgent || sending) return;

    setSending(true);
    setThreadError(null);
    try {
      const updated = await apiRequest<VirtualAgentThreadResponse>(
        `/api/virtual-office/agents/${encodeURIComponent(selectedDbAgent.id)}/messages`,
        { method: "POST", body: { content }, timeoutMs: 120_000 },
      );
      setThread(updated);
      setDraftMessage("");
    } catch (error) {
      setThreadError(
        error instanceof ApiError ? error.message : "Envoi du message impossible.",
      );
    } finally {
      setSending(false);
    }
  };

  const handleLogout = async () => {
    setLoggingOut(true);
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
    } finally {
      router.push("/login");
      router.refresh();
    }
  };

  const visibleSlots = useMemo(
    () => SORTED_SLOTS.filter((slot) => slot.phase <= phase),
    [phase],
  );

  const activeProjectsCount = useMemo(() => {
    const byStatus = overview?.supervision.missions_by_status ?? {};
    return Object.entries(byStatus).reduce((sum, [st, count]) => {
      if (["completed", "cancelled", "failed"].includes(st.toLowerCase())) return sum;
      return sum + (Number.isFinite(count) ? count : 0);
    }, 0);
  }, [overview]);

  const pendingDecisionsCount = useMemo(() => {
    const gov = overview?.supervision.pending_governance_requests ?? 0;
    const drafts = Number(overview?.awa_summary?.proposed_drafts_count ?? 0);
    return gov + (Number.isFinite(drafts) ? drafts : 0);
  }, [overview]);

  const enabledAgentsCount = useMemo(
    () => (overview?.agents ?? []).filter((a) => a.is_enabled).length,
    [overview],
  );
  const standbyAgentsCount = useMemo(
    () => (overview?.agents ?? []).filter((a) => !a.is_enabled).length,
    [overview],
  );

  const activeVisibleCount = overview
    ? visibleSlots.filter((s) => agentsBySlug.get(s.slug)?.is_enabled).length
    : visibleSlots.filter((s) => s.phase === 1).length;
  const standbyVisibleCount = visibleSlots.length - activeVisibleCount;

  const gridPaths = useMemo(() => {
    const paths: string[] = [];
    for (let i = 1; i < 14; i += 1) {
      const a = iso(i, 0);
      const b = iso(i, 14);
      const c = iso(0, i);
      const d = iso(14, i);
      paths.push(`M${a[0]},${a[1]} L${b[0]},${b[1]} M${c[0]},${c[1]} L${d[0]},${d[1]}`);
    }
    return paths;
  }, []);

  const selectedFirstName = (selectedDbAgent?.display_name || selectedSlot?.fallbackName || "").split(
    " ",
  )[0];
  const selectedMessages: VirtualAgentMessageItem[] = thread?.messages ?? [];

  return (
    <div
      className="min-h-screen font-mono text-[#e8e9f5]"
      style={{
        background: "radial-gradient(ellipse at 50% 30%, #14162e, #0a0b14 70%)",
      }}
    >
      {/* Minimal exact header matching Doc/NEXORA — Bureau des agents.html */}
      <header className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2.5 border-b border-[#2a2c4a] bg-[#0a0b14cc] px-4 py-3 backdrop-blur-md">
        <div
          className="text-lg font-bold tracking-[0.2em]"
          style={{
            background: "linear-gradient(90deg, #8b7cf6, #4fd1ff, #ff5fa2)",
            WebkitBackgroundClip: "text",
            backgroundClip: "text",
            color: "transparent",
          }}
        >
          NEXORA
          <small className="ml-2 text-[13px] font-normal tracking-[0.05em] text-[#8a8fb0]">
            Bureau des agents · propulsé par Antigravity
          </small>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setPhase(1)}
            className={`rounded-full border px-3 py-1.5 text-xs transition ${
              phase === 1
                ? "border-[#6d6fb8] bg-[#1d1f3d] text-[#e8e9f5]"
                : "border-[#2a2c4a] bg-[#141527] text-[#8a8fb0] hover:text-[#e8e9f5]"
            }`}
          >
            Phase 1 · 5 agents
          </button>
          <button
            type="button"
            onClick={() => setPhase(2)}
            className={`rounded-full border px-3 py-1.5 text-xs transition ${
              phase === 2
                ? "border-[#6d6fb8] bg-[#1d1f3d] text-[#e8e9f5]"
                : "border-[#2a2c4a] bg-[#141527] text-[#8a8fb0] hover:text-[#e8e9f5]"
            }`}
          >
            Phase 2 · 23 agents
          </button>
          <span className="rounded-full border border-[#2a2c4a] bg-[#141527] px-3 py-1.5 text-xs text-[#8a8fb0]">
            ⚙ Propulsé par Antigravity
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#2a2c4a] bg-[#141527] px-3 py-1.5 text-xs text-[#8a8fb0]">
            <span
              className="inline-block h-2 w-2 rounded-full"
              style={{
                backgroundColor:
                  liveStatus === "connected" ? "#34d399" : overviewError ? "#ff5fa2" : "#f5c26b",
              }}
              title={`Flux temps réel : ${liveStatus}`}
            />
            {loading
              ? "Chargement…"
              : `${activeVisibleCount} actif(s)${
                  standbyVisibleCount > 0 ? ` · ${standbyVisibleCount} en veille` : ""
                } · ${clock}`}
          </span>
          <button
            type="button"
            onClick={() => void handleLogout()}
            disabled={loggingOut}
            title={`Déconnexion (${userEmail})`}
            aria-label="Déconnexion"
            className="inline-flex items-center justify-center rounded-full border border-[#2a2c4a] bg-[#141527] p-1.5 text-[#8a8fb0] transition hover:border-[#ff5fa2]/60 hover:text-[#e8e9f5] disabled:opacity-50"
          >
            <LogOut className="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      {/* Legend */}
      <div className="flex flex-wrap gap-3 px-4 pt-2.5 text-[11px] text-[#8a8fb0]">
        {DEPARTMENTS.map((dept) => (
          <span key={dept.key} className="inline-flex items-center gap-1.5">
            <i
              className="inline-block h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: dept.color }}
            />
            {dept.label}
          </span>
        ))}
        <span className="inline-flex items-center gap-1.5">
          <i className="inline-block h-2.5 w-2.5 rounded-full bg-[#4fd1ff]" />
          Secrétariat Général
        </span>
      </div>

      {overviewError ? (
        <div
          role="alert"
          className="mx-auto mt-3 max-w-[760px] rounded-xl border border-[#ff5fa2]/50 bg-[#ff5fa2]/10 px-4 py-2 text-xs text-[#ff5fa2]"
        >
          {overviewError}
        </div>
      ) : null}

      {/* Exact Isometric Office SVG */}
      <main className="px-2 pb-8">
        <svg
          id="nexora-bureau-scene"
          viewBox="0 0 1000 640"
          role="img"
          aria-label="Bureau isométrique de NEXORA"
          className="mx-auto block w-full max-w-[1000px]"
        >
          <defs>
            <linearGradient id="nexora-wg" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#ffb066" />
              <stop offset="100%" stopColor="#b8531f" />
            </linearGradient>
          </defs>

          <WallPanel axis="x" />
          <WallPanel axis="y" />

          {/* Floor */}
          <polygon
            points={pts([iso(0, 0), iso(14, 0), iso(14, 14), iso(0, 14)])}
            fill="#0e0f1f"
            stroke="#1f2140"
          />
          {gridPaths.map((d) => (
            <path key={d} d={d} stroke="#fff" strokeOpacity="0.035" />
          ))}

          {/* Department neon pads */}
          {DEPARTMENTS.map((dept, idx) => {
            const [ax, ay] = dept.origin;
            const [lx, ly] = iso(ax + 0.4, ay + 5.8);
            return (
              <g key={dept.key}>
                <polygon
                  points={pts([iso(ax, ay), iso(ax + 6, ay), iso(ax + 6, ay + 6), iso(ax, ay + 6)])}
                  fill={dept.color}
                  fillOpacity="0.09"
                  stroke={dept.color}
                  strokeWidth="2"
                  style={{ filter: `drop-shadow(0 0 6px ${dept.color})` }}
                />
                <text
                  transform={`translate(${lx},${ly}) matrix(.894 .447 0 1 0 0)`}
                  fontSize="11"
                  fontWeight="700"
                  letterSpacing="3"
                  fill={dept.color}
                  opacity="0.6"
                >
                  {`[0${idx + 1}] ${dept.label.toUpperCase()}`}
                </text>
              </g>
            );
          })}

          {/* Center Secrétariat Général pad */}
          <polygon
            points={pts([iso(6, 6), iso(8, 6), iso(8, 8), iso(6, 8)])}
            fill="#4fd1ff"
            fillOpacity="0.14"
            stroke="#4fd1ff"
            strokeWidth="1.5"
            style={{ filter: "drop-shadow(0 0 6px #4fd1ff)" }}
          />

          {/* Plants */}
          {PLANT_POSITIONS.map(([px, py]) => (
            <PlantGraphic key={`${px}-${py}`} x={px} y={py} />
          ))}

          {/* Agents */}
          {visibleSlots.map((slot) => {
            const [ax, ay] = iso(slot.x, slot.y);
            const scale = slot.isLead ? 1.4 : slot.isAwa ? 1.2 : 1;
            const labelWidth = slot.shortLabel.length * 5.7 + 22;
            const labelY = -(46 * scale + 14);
            const dbAgent = agentsBySlug.get(slot.slug);
            const isEnabled = dbAgent ? dbAgent.is_enabled : slot.phase === 1;
            const isSpecialist = slot.hasDesk && !slot.isAwa;

            return (
              <g
                key={slot.slug}
                role="button"
                tabIndex={0}
                aria-label={`Écrire à ${dbAgent?.display_name ?? slot.fallbackName}`}
                className={`nexora-ag${isSpecialist ? " is-sp" : ""}`}
                transform={`translate(${ax},${ay})`}
                opacity={isEnabled ? 1 : 0.78}
                onClick={() => openAgentModal(slot)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    openAgentModal(slot);
                  }
                }}
              >
                <rect x="-30" y="-56" width="60" height="82" fill="transparent" />
                <RobotGraphic color={slot.color} scale={scale} beam={slot.isLead} />

                {slot.hasDesk ? (
                  <g transform="translate(0,17)">
                    <polygon points="-37,6 0,24.7 37,6 37,0 0,-18.7 -37,0" fill="#1a1b30" />
                    <polygon points="0,-18.7 37,0 0,18.7 -37,0" fill="#2b2d4a" />
                    <polygon points="8,2 22,-5 22,-15 8,-8" fill={slot.color} opacity="0.75" />
                  </g>
                ) : null}

                <g className="nexora-lb" transform={`translate(0,${labelY})`}>
                  <rect
                    x={-labelWidth / 2}
                    y="-8"
                    width={labelWidth}
                    height="16"
                    rx="8"
                    fill="#12132a"
                    stroke="#2a2c4a"
                  />
                  <circle cx={-labelWidth / 2 + 9} r="3" fill={isEnabled ? slot.color : "#8a8fb0"} />
                  <text x={-labelWidth / 2 + 16} y="3.5" fontSize="10" fill="#dcdcf0">
                    {slot.shortLabel}
                  </text>
                </g>
              </g>
            );
          })}
        </svg>

        {/* Exact KPI strip powered by real PostgreSQL counts */}
        <section className="mx-auto mb-3 grid max-w-[760px] grid-cols-2 gap-2.5 px-4 sm:grid-cols-4">
          <div className="rounded-[14px] border border-[#2a2c4a] bg-gradient-to-br from-[#181a34] to-[#101126] px-3.5 py-3">
            <span className="block truncate text-[11px] uppercase tracking-[0.08em] text-[#8a8fb0]">
              Agents actifs
            </span>
            <b className="mt-1 block text-[22px] text-white">
              {overview ? enabledAgentsCount : "—"}
            </b>
          </div>
          <div className="rounded-[14px] border border-[#2a2c4a] bg-gradient-to-br from-[#181a34] to-[#101126] px-3.5 py-3">
            <span className="block truncate text-[11px] uppercase tracking-[0.08em] text-[#8a8fb0]">
              Projets actifs
            </span>
            <b className="mt-1 block text-[22px] text-white">
              {overview ? activeProjectsCount : "—"}
            </b>
          </div>
          <div className="rounded-[14px] border border-[#2a2c4a] bg-gradient-to-br from-[#181a34] to-[#101126] px-3.5 py-3">
            <span className="block truncate text-[11px] uppercase tracking-[0.08em] text-[#8a8fb0]">
              À valider
            </span>
            <b className="mt-1 block text-[22px] text-white">
              {overview ? pendingDecisionsCount : "—"}
            </b>
          </div>
          <div className="rounded-[14px] border border-[#2a2c4a] bg-gradient-to-br from-[#181a34] to-[#101126] px-3.5 py-3">
            <span className="block truncate text-[11px] uppercase tracking-[0.08em] text-[#8a8fb0]">
              En veille
            </span>
            <b className="mt-1 block text-[22px] text-white">
              {overview ? standbyAgentsCount : "—"}
            </b>
          </div>
        </section>

        {/* Exact Secrétaire Générale summary bar — clickable to message Awa */}
        <button
          type="button"
          onClick={() => {
            const awaSlot = BUREAU_SLOTS.find((s) => s.slug === "awa");
            if (awaSlot) openAgentModal(awaSlot);
          }}
          className="mx-auto block w-[calc(100%-2rem)] max-w-[760px] rounded-[14px] border border-[#2a2c4a] bg-[#141527] px-5 py-3.5 text-left transition hover:border-[#4fd1ff]/60"
        >
          <b className="text-[11px] tracking-[0.15em] text-[#4fd1ff]">● SEC. GÉNÉRALE</b>
          <p className="mt-1.5 text-[15px] text-[#e8e9f5]">
            {pendingDecisionsCount} décision(s) à valider, {activeProjectsCount} projet(s) actif(s).
            Cliquez sur n&apos;importe quel agent pour envoyer un message.
          </p>
        </button>
      </main>

      {/* Agent Messaging Modal matching Doc/NEXORA — Bureau des agents.html */}
      {selectedSlot ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="nexora-agent-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#05060dd9] p-4 backdrop-blur-md"
          onClick={(e) => {
            if (e.target === e.currentTarget) closeModal();
          }}
        >
          <button
            type="button"
            onClick={closeModal}
            aria-label="Fermer la discussion"
            className="fixed right-4 top-4 inline-flex items-center justify-center rounded-full border border-[#2a2c4a] bg-[#141527] p-2 text-[#8a8fb0] transition hover:border-[#6d6fb8] hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>

          <div className="max-h-full w-full max-w-[680px] overflow-auto p-3 text-center">
            <svg viewBox="-40 -90 80 150" width="120" height="175" className="mx-auto">
              <RobotGraphic color={selectedSlot.color} scale={1.55} beam />
            </svg>

            <h2 id="nexora-agent-modal-title" className="mt-1 text-3xl font-semibold text-white">
              {selectedDbAgent?.display_name ?? selectedSlot.fallbackName}
            </h2>
            <p className="mt-0.5 text-xs uppercase tracking-[0.1em] text-[#8a8fb0]">
              {selectedDbAgent?.role_title ?? selectedSlot.fallbackRole}
            </p>
            <p className="my-2.5 text-[15px] text-[#f5c26b]">
              PDG · « Bonjour {selectedFirstName} »
            </p>

            {/* Real persistent messages area */}
            <div
              ref={messagesBoxRef}
              data-testid="bureau-agent-messages"
              className="max-h-[34vh] space-y-3 overflow-auto rounded-2xl border border-[#2a2c4a] bg-[#141527] p-4 text-left text-[13px] leading-relaxed whitespace-pre-wrap"
            >
              <div className="text-[#dcdcf0]">
                <p>Bonjour PDG !</p>
                <p className="mt-2">
                  Je suis {selectedDbAgent?.display_name ?? selectedSlot.fallbackName},{" "}
                  {selectedDbAgent?.role_title ?? selectedSlot.fallbackRole}.{" "}
                  {selectedDbAgent?.is_enabled
                    ? "Je suis en mode Discussion (aucun fichier modifié, aucune commande lancée)."
                    : "Je suis actuellement en veille (Phase 2 — agent non activé)."}
                </p>
                <p className="mt-2 text-[#b8bddb]">
                  Ma mission : {selectedDbAgent?.description || selectedSlot.fallbackMission}
                </p>
              </div>

              {loadingThread ? (
                <p className="text-xs text-[#8a8fb0]">Chargement de la conversation...</p>
              ) : null}

              {selectedMessages.map((msg) => (
                <div
                  key={msg.id}
                  className={
                    msg.sender_type === "ceo"
                      ? "border-t border-[#2a2c4a]/60 pt-2.5 text-[#f5c26b]"
                      : "pt-1 text-[#e8e9f5]"
                  }
                >
                  <span className="font-semibold">
                    {msg.sender_type === "ceo" ? "PDG" : selectedFirstName}
                  </span>
                  <span className="ml-2 text-[10px] text-[#8a8fb0]">
                    {formatMessageTime(msg.created_at)}
                  </span>
                  <p className="mt-0.5">{msg.content}</p>
                </div>
              ))}
              {sending ? (
                <div className="border-t border-[#2a2c4a]/60 pt-2.5 text-xs text-[#4fd1ff]">
                  {selectedFirstName} réfléchit via Ollama local…
                </div>
              ) : null}
            </div>

            {threadError ? (
              <p role="alert" className="mt-2 text-xs text-[#ff5fa2]">
                {threadError}
              </p>
            ) : null}

            <form onSubmit={handleSendMessage} className="mt-3 flex flex-wrap gap-2">
              <input
                ref={inputRef}
                type="text"
                value={draftMessage}
                onChange={(e) => setDraftMessage(e.target.value)}
                placeholder={`Écris à ${selectedFirstName}… (Entrée pour envoyer)`}
                disabled={!selectedDbAgent || sending}
                className="min-w-0 flex-1 rounded-[10px] border border-[#3b6fd6] bg-[#0d0e1f] px-3 py-2.5 text-sm text-[#e8e9f5] placeholder:text-[#8a8fb0]/70 disabled:opacity-50"
              />
              <button
                type="submit"
                disabled={!selectedDbAgent || !draftMessage.trim() || sending}
                className="inline-flex items-center gap-1.5 rounded-[10px] border border-[#2a2c4a] bg-[#141527] px-3.5 py-2.5 text-sm text-[#e8e9f5] transition hover:border-[#4fd1ff]/60 disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
                {sending ? "Envoi…" : "Envoyer"}
              </button>
              <button
                type="button"
                disabled
                title="Exécution réelle verrouillée (budget 0 / sandbox hors ligne)"
                className="cursor-not-allowed rounded-[10px] border border-[#8a6a2c] bg-[#141527] px-3.5 py-2.5 text-sm text-[#f5c26b] opacity-55"
              >
                Approuver &amp; exécuter
              </button>
            </form>

            <p className="mt-2 text-[11px] text-[#8a8fb0]">
              {thread?.ollama_enabled
                ? `Propulsé par Ollama local (${thread.ollama_model ?? "qwen2.5:3b"}) · 0 € · Mode Discussion sûre (aucune commande ni modification de fichier).${
                    selectedDbAgent && !selectedDbAgent.is_enabled
                      ? " Agent en veille (Phase 2) : réponse informative uniquement."
                      : ""
                  }`
                : "Messages enregistrés dans PostgreSQL. Mode Discussion sans appel LLM (budget 0) ni exécution autonome."}
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
