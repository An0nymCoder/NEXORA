"use client";

import Link from "next/link";
import { useState } from "react";
import {
  Activity,
  ArrowLeft,
  Bot,
  Briefcase,
  Check,
  CheckCircle2,
  Copy,
  Cpu,
  FlaskConical,
  Lock,
  MessageSquare,
  Network,
  ShieldAlert,
  Users,
} from "lucide-react";

import {
  HQ_COLLAB_STATUS_LABELS,
  HQ_EVENT_LABELS,
  HQ_MESSAGE_TYPE_LABELS,
  HQ_MISSION_STATUS_LABELS,
  HQ_READINESS_LABELS,
  HQ_VALIDATION_LABELS,
  VISUAL_STATE_META,
} from "@/components/virtual-hq/visualStateConfig";
import type {
  VirtualAgentDetailResponse,
  VirtualOfficeActivityResponse,
  VirtualOfficeOverview,
} from "@/lib/types";

interface VirtualHqInspectorProps {
  overview: VirtualOfficeOverview;
  activity: VirtualOfficeActivityResponse | null;
  selectedSpaceId: string | null;
  selectedAgentDetail: VirtualAgentDetailResponse | null;
  loadingAgent: boolean;
  onSelectAgent: (agentId: string) => void;
  onClearAgent: () => void;
}

function CopyShortId({ id }: { id: string }) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(id);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard indisponible
    }
  }

  return (
    <button
      type="button"
      onClick={() => void handleCopy()}
      title={`Copier l'identifiant complet (${id})`}
      className="inline-flex items-center gap-1 rounded border border-nexora-border/70 px-1.5 py-0.5 font-mono text-[10px] text-nexora-muted transition hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
    >
      <span>#{id.slice(0, 8)}</span>
      {copied ? <Check className="h-2.5 w-2.5 text-nexora-emerald" /> : <Copy className="h-2.5 w-2.5" />}
    </button>
  );
}

export function VirtualHqInspector({
  overview,
  activity,
  selectedSpaceId,
  selectedAgentDetail,
  loadingAgent,
  onSelectAgent,
  onClearAgent,
}: VirtualHqInspectorProps) {
  const space = overview.spaces.find((s) => s.id === selectedSpaceId) ?? null;

  if (loadingAgent) {
    return (
      <div className="nexora-panel rounded-2xl p-5 font-mono text-xs text-nexora-muted">
        Chargement de la fiche agent...
      </div>
    );
  }

  if (selectedAgentDetail) {
    const ag = selectedAgentDetail.agent;
    const meta = VISUAL_STATE_META[ag.visual_state];
    const missionStatus = selectedAgentDetail.current_mission
      ? (HQ_MISSION_STATUS_LABELS[selectedAgentDetail.current_mission.status] ??
        selectedAgentDetail.current_mission.status)
      : null;
    const readinessLabel = selectedAgentDetail.current_mission
      ? (HQ_READINESS_LABELS[selectedAgentDetail.current_mission.execution_readiness] ??
        selectedAgentDetail.current_mission.execution_readiness)
      : null;

    return (
      <div
        className="nexora-panel space-y-4 rounded-2xl p-5"
        data-testid="virtual-hq-agent-profile"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-2.5">
          <button
            type="button"
            onClick={onClearAgent}
            className="inline-flex items-center gap-1.5 rounded-lg border border-nexora-border px-2.5 py-1 font-mono text-xs text-nexora-cyan hover:border-nexora-cyan/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            {space ? `Retour à ${space.name}` : "Retour à la salle"}
          </button>
          <CopyShortId id={ag.id} />
        </div>

        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${meta.badgeClass}`}
              >
                <span className={`h-2 w-2 rounded-full ${meta.dotClass}`} />
                {meta.label}
              </span>
              {!ag.is_enabled ? (
                <span className="inline-flex items-center gap-1 rounded-full border border-slate-600/50 bg-slate-800/80 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                  <Lock className="h-2.5 w-2.5" /> En réserve
                </span>
              ) : null}
            </div>
            <h2 className="mt-2 text-lg font-semibold text-white">{ag.display_name}</h2>
            <p className="text-xs text-nexora-muted">
              {ag.role_title} · {ag.department_name}
            </p>
          </div>
          <button
            type="button"
            onClick={onClearAgent}
            className="rounded-lg border border-nexora-border px-2.5 py-1 font-mono text-xs text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Fermer
          </button>
        </div>

        <p className="text-xs text-nexora-text">{ag.description || "Aucune description."}</p>
        <p className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-2.5 font-mono text-[11px] text-nexora-muted">
          Motif d&apos;état : {ag.state_reason} · Exécution autonome :{" "}
          {ag.is_executable ? "Autorisée" : "Verrouillée"}
        </p>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/50 p-3">
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
              Compétences ({ag.skills.length})
            </p>
            <div className="mt-1.5 flex flex-wrap gap-1">
              {ag.skills.length === 0 ? (
                <span className="text-xs text-nexora-muted">Aucune compétence approuvée</span>
              ) : (
                ag.skills.map((s) => (
                  <span
                    key={s}
                    className="rounded border border-nexora-border px-1.5 py-0.5 font-mono text-[10px] text-nexora-cyan"
                  >
                    {s}
                  </span>
                ))
              )}
            </div>
          </div>

          <div className="rounded-xl border border-nexora-border bg-nexora-bg/50 p-3">
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
              Autorisations de gouvernance
            </p>
            <div className="mt-1.5 flex flex-wrap gap-1">
              {ag.permissions.length === 0 ? (
                <span className="text-xs text-nexora-muted">Aucune autorisation étendue</span>
              ) : (
                ag.permissions.map((p) => (
                  <span
                    key={p}
                    className="rounded border border-nexora-border px-1.5 py-0.5 font-mono text-[10px] text-nexora-amber"
                  >
                    {p}
                  </span>
                ))
              )}
            </div>
          </div>
        </div>

        <div className="space-y-1.5 rounded-xl border border-nexora-border bg-nexora-bg/50 p-3">
          <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
            Mission actuelle
          </p>
          {selectedAgentDetail.current_mission ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-sm font-medium text-white">
                  {selectedAgentDetail.current_mission.title}
                </p>
                <p className="font-mono text-[11px] text-nexora-muted">
                  Statut : {missionStatus} · Préparation : {readinessLabel}
                </p>
              </div>
              <Link
                href={`/missions/${selectedAgentDetail.current_mission.id}`}
                className="rounded-lg border border-nexora-cyan/40 px-2.5 py-1 font-mono text-[11px] text-nexora-cyan hover:bg-nexora-cyan/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Ouvrir
              </Link>
            </div>
          ) : (
            <p className="text-xs text-nexora-muted">Aucune mission active assignée.</p>
          )}
        </div>

        {selectedAgentDetail.deliverables.length > 0 ? (
          <div className="space-y-1.5">
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
              Livrables ({selectedAgentDetail.deliverables.length})
            </p>
            {selectedAgentDetail.deliverables.map((d) => (
              <div
                key={d.id}
                className="flex items-center justify-between rounded-lg border border-nexora-border bg-nexora-bg/40 px-3 py-1.5 text-xs"
              >
                <span className="text-white">{d.title}</span>
                <span className="font-mono text-[10px] text-nexora-amber">
                  {HQ_VALIDATION_LABELS[d.validation_status] ?? d.validation_status}
                </span>
              </div>
            ))}
          </div>
        ) : null}

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
              Communications récentes ({selectedAgentDetail.communications.length})
            </p>
            {selectedAgentDetail.communications.length === 0 ? (
              <p className="text-xs text-nexora-muted">Aucun message récent.</p>
            ) : (
              selectedAgentDetail.communications.slice(0, 4).map((m) => (
                <div
                  key={m.id}
                  className="rounded-lg border border-nexora-border bg-nexora-bg/40 p-2 text-xs text-nexora-text"
                >
                  <span className="font-mono text-[10px] text-nexora-cyan">
                    {HQ_MESSAGE_TYPE_LABELS[m.message_type] ?? m.message_type}
                  </span>
                  <p className="mt-0.5 line-clamp-2">{m.content}</p>
                </div>
              ))
            )}
          </div>

          <div className="space-y-1.5">
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
              Historique ({selectedAgentDetail.history.length})
            </p>
            {selectedAgentDetail.history.length === 0 ? (
              <p className="text-xs text-nexora-muted">Aucune activité enregistrée.</p>
            ) : (
              selectedAgentDetail.history.slice(0, 4).map((h) => (
                <div
                  key={h.id}
                  className="rounded-lg border border-nexora-border bg-nexora-bg/40 p-2 text-xs text-nexora-text"
                >
                  <span className="font-mono text-[10px] text-nexora-violet">
                    {HQ_EVENT_LABELS[h.event_type] ?? h.event_type}
                  </span>
                  <p className="mt-0.5 line-clamp-2">{h.summary}</p>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-2 pt-1">
          <Link
            href={`/agents/${ag.id}`}
            className="rounded-xl border border-nexora-cyan/40 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Fiche complète →
          </Link>
        </div>
      </div>
    );
  }

  // CEO Office
  if (space?.room_type === "ceo_office") {
    return (
      <div className="nexora-panel space-y-4 rounded-2xl p-5" data-testid="virtual-hq-ceo-office">
        <div className="flex items-center justify-between border-b border-nexora-border pb-3">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-amber">
              Étage 1 · Direction Générale
            </p>
            <h2 className="text-lg font-semibold text-white">CEO Office</h2>
          </div>
          <Link
            href="/governance"
            className="rounded-xl border border-nexora-amber/40 bg-nexora-amber/10 px-3 py-1.5 font-mono text-xs text-nexora-amber focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Décisions ({overview.supervision.pending_governance_requests})
          </Link>
        </div>
        <div className="grid grid-cols-2 gap-2.5 font-mono sm:grid-cols-4">
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Missions</p>
            <p className="mt-1 text-lg font-semibold text-white">
              {overview.supervision.missions_total}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Responsables actifs</p>
            <p className="mt-1 text-lg font-semibold text-nexora-emerald">
              {overview.supervision.enabled_leads}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Approbations CEO</p>
            <p className="mt-1 text-lg font-semibold text-nexora-amber">
              {overview.supervision.pending_governance_requests}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Événements récents</p>
            <p className="mt-1 text-lg font-semibold text-nexora-cyan">
              {overview.recent_events.length}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            href="/awa"
            className="rounded-xl border border-nexora-cyan/40 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Accéder à Awa
          </Link>
          <Link
            href="/missions"
            className="rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Missions
          </Link>
          <Link
            href="/supervision"
            className="rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Supervision
          </Link>
          <Link
            href="/finops"
            className="rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Budget FinOps
          </Link>
          <Link
            href="/audit"
            className="rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Rapports &amp; Audit
          </Link>
        </div>
      </div>
    );
  }

  // Awa Office
  if (space?.room_type === "awa_office") {
    const awa = overview.agents.find((a) => a.slug === "awa");
    return (
      <div className="nexora-panel space-y-4 rounded-2xl p-5" data-testid="virtual-hq-awa-office">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-3">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-cyan">
              Étage 1 · Assistante Centrale
            </p>
            <h2 className="text-lg font-semibold text-white">Bureau d&apos;Awa</h2>
          </div>
          {awa ? (
            <button
              type="button"
              onClick={() => onSelectAgent(awa.id)}
              className="rounded-xl border border-nexora-cyan/40 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              Profil Awa ({VISUAL_STATE_META[awa.visual_state].label})
            </button>
          ) : null}
        </div>
        <p className="text-xs text-nexora-muted">
          {awa?.description ?? "Coordination centrale, planification structurée et gouvernance CEO."}
        </p>
        <div className="grid grid-cols-3 gap-2.5 font-mono">
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Plans proposés</p>
            <p className="mt-1 text-base font-semibold text-white">
              {String(overview.awa_summary.proposed_drafts_count ?? 0)}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Missions coordonnées</p>
            <p className="mt-1 text-base font-semibold text-nexora-cyan">
              {String(overview.awa_summary.coordinated_missions_count ?? 0)}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Approbations en attente</p>
            <p className="mt-1 text-base font-semibold text-nexora-amber">
              {String(overview.awa_summary.pending_governance_requests ?? 0)}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            href="/awa"
            className="rounded-xl border border-nexora-cyan/40 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Mode rapide · Awa
          </Link>
          <Link
            href="/awa/plans"
            className="rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Planification guidée
          </Link>
        </div>
      </div>
    );
  }

  // Department View
  if (space?.room_type === "department") {
    const dept = overview.departments.find((d) => d.room_id === space.id);
    const deptAgents = overview.agents.filter((a) => a.department_slug === space.department_slug);
    return (
      <div
        className="nexora-panel space-y-4 rounded-2xl p-5"
        data-testid="virtual-hq-department-view"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-3">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-cyan">
              Département · Responsable {dept?.lead_name ?? space.lead_slug}
            </p>
            <h2 className="text-lg font-semibold text-white">{space.name}</h2>
          </div>
          {dept ? (
            <Link
              href={`/departments/${dept.id}`}
              className="rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              Détails département →
            </Link>
          ) : null}
        </div>
        <p className="text-xs text-nexora-muted">{dept?.mission ?? space.description}</p>
        <div className="grid grid-cols-3 gap-2.5 font-mono">
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Missions</p>
            <p className="mt-1 text-base font-semibold text-white">{dept?.missions_total ?? 0}</p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Livrables</p>
            <p className="mt-1 text-base font-semibold text-nexora-emerald">
              {dept?.deliverables_count ?? 0}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Agents en réserve</p>
            <p className="mt-1 text-base font-semibold text-slate-400">
              {dept?.agents_disabled ?? 0}
            </p>
          </div>
        </div>
        <div className="space-y-1.5">
          <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
            Effectif du département ({deptAgents.length})
          </p>
          <div className="flex flex-wrap gap-1.5">
            {deptAgents.map((ag) => {
              const meta = VISUAL_STATE_META[ag.visual_state];
              return (
                <button
                  key={ag.id}
                  type="button"
                  onClick={() => onSelectAgent(ag.id)}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${meta.badgeClass}`}
                >
                  <span className={`h-2 w-2 rounded-full ${meta.dotClass}`} />
                  {ag.display_name} {ag.is_lead ? "(Responsable)" : ""}
                </button>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  // Meeting Room
  if (space?.room_type === "meeting_room") {
    const room = overview.meeting_rooms.find((r) => r.room_id === space.id);
    return (
      <div className="nexora-panel space-y-3 rounded-2xl p-5" data-testid="virtual-hq-meeting-room">
        <div className="flex items-center justify-between border-b border-nexora-border pb-3">
          <div>
            <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-amber">
              Étage 0 · Salle de réunion
            </p>
            <h2 className="text-lg font-semibold text-white">{space.name}</h2>
          </div>
          <span
            className={`rounded-full border px-2.5 py-0.5 font-mono text-xs ${
              room?.status === "occupied"
                ? "border-nexora-amber/40 bg-nexora-amber/10 text-nexora-amber"
                : "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald"
            }`}
          >
            {room?.status === "occupied" ? "Réunion active" : "Disponible"}
          </span>
        </div>
        {room?.status === "occupied" ? (
          <div className="space-y-2 text-xs">
            <p className="font-medium text-white">{room.topic || "Collaboration inter-équipes"}</p>
            {room.mission_title ? (
              <p className="font-mono text-nexora-cyan">Mission : {room.mission_title}</p>
            ) : null}
            <p className="text-nexora-muted">
              Participants : {room.participants.join(", ") || "Non spécifiés"}
            </p>
          </div>
        ) : (
          <p className="text-xs text-nexora-muted">
            Aucune réunion ou collaboration active n&apos;occupe actuellement cette salle.
          </p>
        )}
      </div>
    );
  }

  // Collaboration Hub
  if (space?.room_type === "collaboration_hub") {
    const collabs = activity?.collaborations ?? [];
    const deliverables = activity?.deliverables ?? [];
    return (
      <div
        className="nexora-panel space-y-4 rounded-2xl p-5"
        data-testid="virtual-hq-collaboration-hub"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-3">
          <div className="flex items-center gap-2">
            <Network className="h-4 w-4 text-nexora-violet" />
            <h2 className="text-lg font-semibold text-white">Collaboration Hub</h2>
          </div>
          <Link
            href="/collaboration"
            className="rounded-xl border border-nexora-violet/40 px-3 py-1.5 font-mono text-xs text-nexora-violet focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Ouvrir Collaboration →
          </Link>
        </div>
        <div className="space-y-2">
          <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
            Collaborations ({collabs.length}) · Livrables partagés ({deliverables.length})
          </p>
          {collabs.length === 0 ? (
            <p className="text-xs text-nexora-muted">
              Aucune collaboration enregistrée pour le moment.
            </p>
          ) : (
            collabs.slice(0, 5).map((c) => (
              <div
                key={c.id}
                className="rounded-xl border border-nexora-border bg-nexora-bg/50 p-2.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-nexora-violet">
                    {HQ_COLLAB_STATUS_LABELS[c.status] ?? c.status}
                  </span>
                  <span className="font-mono text-[10px] text-nexora-muted">
                    {new Date(c.updated_at).toLocaleString("fr-FR")}
                  </span>
                </div>
                <p className="mt-1 text-white">{c.request_message}</p>
              </div>
            ))
          )}
        </div>
      </div>
    );
  }

  // Operations Center
  if (space?.room_type === "operations_center") {
    const spent = overview.supervision.budget_spent_usd ?? 0;
    const limit = overview.supervision.budget_limit_usd ?? 0;
    return (
      <div
        className="nexora-panel space-y-4 rounded-2xl p-5"
        data-testid="virtual-hq-operations-center"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-3">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-nexora-cyan" />
            <h2 className="text-lg font-semibold text-white">Centre des opérations</h2>
          </div>
          <Link
            href="/supervision"
            className="rounded-xl border border-nexora-cyan/40 px-3 py-1.5 font-mono text-xs text-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            Centre de supervision →
          </Link>
        </div>
        <div className="grid grid-cols-2 gap-2.5 font-mono sm:grid-cols-4">
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Sessions actives</p>
            <p className="mt-1 text-base font-semibold text-white">
              {overview.supervision.runtime_sessions_active ?? 0}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Notifications en file</p>
            <p className="mt-1 text-base font-semibold text-nexora-cyan">
              {overview.supervision.outbox_pending_count ?? 0}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Alertes d&apos;envoi</p>
            <p className="mt-1 text-base font-semibold text-nexora-pink">
              {overview.supervision.outbox_failed_count ?? 0}
            </p>
          </div>
          <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
            <p className="text-[10px] text-nexora-muted">Budget IA</p>
            <p className="mt-1 text-base font-semibold text-nexora-emerald">
              ${spent.toFixed(2)}
              {limit > 0 ? (
                <span className="text-xs font-normal text-nexora-muted">
                  {" "}
                  / ${limit.toFixed(2)}
                </span>
              ) : null}
            </p>
          </div>
        </div>
      </div>
    );
  }

  // R&D Laboratory
  if (space?.room_type === "rd_lab") {
    return (
      <div className="nexora-panel space-y-4 rounded-2xl p-5" data-testid="virtual-hq-rd-lab">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-3">
          <div className="flex items-center gap-2">
            <FlaskConical className="h-4 w-4 text-purple-400" />
            <h2 className="text-lg font-semibold text-white">Laboratoire R&amp;D</h2>
          </div>
          <span
            className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] ${
              overview.planning_enabled
                ? "border-nexora-cyan/40 bg-nexora-cyan/10 text-nexora-cyan"
                : "border-purple-400/40 bg-purple-400/10 text-purple-300"
            }`}
          >
            {overview.planning_enabled ? "Planification IA active" : "Espace préparatoire"}
          </span>
        </div>
        <p className="text-xs text-nexora-muted">
          Zones réservées à l&apos;expérimentation produit et à la veille technologique.
        </p>
        <div className="grid gap-2 sm:grid-cols-3">
          {space.sub_spaces.map((sub) => (
            <div key={sub} className="rounded-xl border border-nexora-border bg-nexora-bg/50 p-3">
              <p className="text-xs font-medium text-white">{sub}</p>
              <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                {overview.runtime_enabled ? "Prêt pour expérimentation" : "En veille supervisée"}
              </p>
            </div>
          ))}
        </div>
      </div>
    );
  }

  // Default Virtual Headquarters Overview
  const spent = overview.supervision.budget_spent_usd ?? 0;
  const limit = overview.supervision.budget_limit_usd ?? 0;

  return (
    <div
      className="nexora-panel space-y-4 rounded-2xl p-5"
      data-testid="virtual-hq-default-inspector"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-3">
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4 text-nexora-cyan" />
          <h2 className="text-base font-semibold text-white">
            Vue générale — {overview.organization.name}
          </h2>
        </div>
        <span className="font-mono text-xs text-nexora-muted">
          Cliquez sur un espace ou un avatar pour l&apos;inspecter
        </span>
      </div>

      <div className="grid grid-cols-2 gap-2.5 font-mono sm:grid-cols-5">
        <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
          <p className="flex items-center gap-1 text-[10px] text-nexora-muted">
            <Bot className="h-3 w-3" /> Responsables
          </p>
          <p className="mt-1 text-lg font-semibold text-nexora-emerald">
            {overview.supervision.enabled_leads}
          </p>
        </div>
        <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
          <p className="flex items-center gap-1 text-[10px] text-nexora-muted">
            <Lock className="h-3 w-3" /> En réserve
          </p>
          <p className="mt-1 text-lg font-semibold text-slate-300">
            {overview.supervision.disabled_specialists}
          </p>
        </div>
        <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
          <p className="flex items-center gap-1 text-[10px] text-nexora-muted">
            <Briefcase className="h-3 w-3" /> Missions
          </p>
          <p className="mt-1 text-lg font-semibold text-white">
            {overview.supervision.missions_total}
          </p>
        </div>
        <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
          <p className="flex items-center gap-1 text-[10px] text-nexora-muted">
            <ShieldAlert className="h-3 w-3" /> Gouvernance
          </p>
          <p className="mt-1 text-lg font-semibold text-nexora-amber">
            {overview.supervision.pending_governance_requests}
          </p>
        </div>
        <div className="col-span-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 sm:col-span-1">
          <p className="text-[10px] text-nexora-muted">Budget IA</p>
          <p className="mt-1 text-base font-semibold text-nexora-emerald">
            ${spent.toFixed(2)}
            {limit > 0 ? (
              <span className="block text-[10px] font-normal text-nexora-muted">
                sur ${limit.toFixed(2)}
              </span>
            ) : null}
          </p>
        </div>
      </div>

      <div className="space-y-2">
        <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
          Activité récente ({overview.recent_events.length})
        </p>
        {overview.recent_events.length === 0 ? (
          <p className="flex items-center gap-1.5 text-xs text-nexora-muted">
            <CheckCircle2 className="h-3.5 w-3.5 text-nexora-emerald" />
            Aucun événement récent.
          </p>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2">
            {overview.recent_events.slice(0, 4).map((ev) => (
              <div
                key={ev.id}
                className="rounded-xl border border-nexora-border bg-nexora-bg/40 p-2.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2 font-mono text-[10px]">
                  <span className="text-nexora-cyan">
                    {HQ_EVENT_LABELS[ev.type] ?? ev.type}
                  </span>
                  <span className="text-nexora-muted">
                    {new Date(ev.created_at).toLocaleTimeString("fr-FR")}
                  </span>
                </div>
                <div className="mt-1.5 flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-nexora-muted capitalize">
                    {ev.aggregate_type}
                  </span>
                  <CopyShortId id={ev.aggregate_id} />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Users className="h-3.5 w-3.5 text-nexora-muted" />
        <span className="font-mono text-[11px] text-nexora-muted">Accès rapide responsables :</span>
        {overview.agents
          .filter((a) => a.is_lead)
          .map((ag) => (
            <button
              key={ag.id}
              type="button"
              onClick={() => onSelectAgent(ag.id)}
              className="rounded-full border border-nexora-border bg-nexora-panel px-2.5 py-0.5 font-mono text-[11px] text-white hover:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              {ag.display_name}
            </button>
          ))}
        <Link
          href="/collaboration"
          className="ml-auto inline-flex items-center gap-1 font-mono text-[11px] text-nexora-violet hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
        >
          <MessageSquare className="h-3 w-3" /> Collaboration Hub
        </Link>
      </div>
    </div>
  );
}
