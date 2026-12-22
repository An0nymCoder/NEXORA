"use client";

import { Building2, Lock, Users } from "lucide-react";

import { VISUAL_STATE_META } from "@/components/virtual-hq/visualStateConfig";
import type {
  VirtualAgentRepresentation,
  VirtualMeetingRoom,
  VirtualSpaceConfig,
} from "@/lib/types";

interface VirtualHqFloorplan2DProps {
  spaces: VirtualSpaceConfig[];
  agents: VirtualAgentRepresentation[];
  meetingRooms: VirtualMeetingRoom[];
  selectedFloor: number | "all";
  selectedSpaceId: string | null;
  selectedAgentId: string | null;
  onSelectSpace: (spaceId: string) => void;
  onSelectAgent: (agentId: string) => void;
}

const FLOOR_TITLES: Record<number, string> = {
  2: "Étage 2 — Laboratoire R&D",
  1: "Étage 1 — Direction & Départements",
  0: "Étage 0 — Opérations, Collaboration & Réunions",
};

function FloorSchematicSvg({
  floor,
  floorSpaces,
  agents,
  selectedSpaceId,
  selectedAgentId,
  onSelectSpace,
  onSelectAgent,
}: {
  floor: number;
  floorSpaces: VirtualSpaceConfig[];
  agents: VirtualAgentRepresentation[];
  selectedSpaceId: string | null;
  selectedAgentId: string | null;
  onSelectSpace: (spaceId: string) => void;
  onSelectAgent: (agentId: string) => void;
}) {
  if (floorSpaces.length === 0) return null;

  const patternId = `hq-floor-grid-${floor}`;
  const scale = 28;
  const pad = 34;
  const minX = Math.min(...floorSpaces.map((s) => s.position.x - s.size.w / 2), -10);
  const maxX = Math.max(...floorSpaces.map((s) => s.position.x + s.size.w / 2), 10);
  const minZ = Math.min(...floorSpaces.map((s) => s.position.z - s.size.d / 2), -7);
  const maxZ = Math.max(...floorSpaces.map((s) => s.position.z + s.size.d / 2), 7);

  const viewW = (maxX - minX) * scale + pad * 2;
  const viewH = (maxZ - minZ) * scale + pad * 2;

  const toX = (x: number) => (x - minX) * scale + pad;
  const toY = (z: number) => (z - minZ) * scale + pad;

  return (
    <div className="overflow-x-auto rounded-xl border border-nexora-border bg-[#070b14] p-2">
      <svg
        viewBox={`0 0 ${viewW} ${viewH}`}
        className="mx-auto h-auto w-full max-w-[920px]"
        role="img"
        aria-label={`Plan architectural de l'étage ${floor}`}
      >
        <defs>
          <pattern id={patternId} width="28" height="28" patternUnits="userSpaceOnUse">
            <path d="M 28 0 L 0 0 0 28" fill="none" stroke="#131e33" strokeWidth="1" />
          </pattern>
        </defs>

        {/* Dalle & grille */}
        <rect
          x="10"
          y="10"
          width={viewW - 20}
          height={viewH - 20}
          rx="14"
          fill={`url(#${patternId})`}
          stroke="#1e293b"
          strokeWidth="2"
        />

        {floorSpaces.map((space) => {
          const rx = toX(space.position.x - space.size.w / 2);
          const ry = toY(space.position.z - space.size.d / 2);
          const rw = space.size.w * scale;
          const rh = space.size.d * scale;
          const isSelected = selectedSpaceId === space.id;
          const roomAgents = agents.filter((a) => a.assigned_room_id === space.id);
          const isMeeting =
            space.room_type === "meeting_room" || space.room_type === "collaboration_hub";

          return (
            <g key={space.id}>
              {/* Empreinte cliquable de la pièce */}
              <rect
                x={rx}
                y={ry}
                width={rw}
                height={rh}
                rx="8"
                fill={space.accent_color}
                fillOpacity={isSelected ? 0.24 : 0.09}
                stroke={isSelected ? "#ffffff" : space.accent_color}
                strokeWidth={isSelected ? 2.5 : 1.5}
                className="cursor-pointer transition-opacity hover:fill-opacity-20"
                onClick={() => onSelectSpace(space.id)}
              />

              {/* Mobilier architectural symbolique */}
              {isMeeting ? (
                <ellipse
                  cx={rx + rw / 2}
                  cy={ry + rh * 0.56}
                  rx={Math.min(rw * 0.28, 36)}
                  ry={Math.min(rh * 0.18, 18)}
                  fill="#0f172a"
                  stroke={space.accent_color}
                  strokeOpacity={0.5}
                  strokeWidth="1.2"
                  pointerEvents="none"
                />
              ) : (
                <>
                  <rect
                    x={rx + rw * 0.18}
                    y={ry + rh * 0.34}
                    width={Math.min(rw * 0.26, 34)}
                    height={Math.min(rh * 0.12, 12)}
                    rx="2"
                    fill="#1e293b"
                    stroke={space.accent_color}
                    strokeOpacity={0.4}
                    pointerEvents="none"
                  />
                  {rw > 90 ? (
                    <rect
                      x={rx + rw * 0.56}
                      y={ry + rh * 0.34}
                      width={Math.min(rw * 0.26, 34)}
                      height={Math.min(rh * 0.12, 12)}
                      rx="2"
                      fill="#1e293b"
                      stroke={space.accent_color}
                      strokeOpacity={0.4}
                      pointerEvents="none"
                    />
                  ) : null}
                </>
              )}

              {/* Titre de salle */}
              <text
                x={rx + rw / 2}
                y={ry + 18}
                textAnchor="middle"
                fill="#f8fafc"
                fontSize="11"
                fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
                fontWeight="600"
                pointerEvents="none"
              >
                {space.name.length > 20 ? `${space.name.slice(0, 18)}…` : space.name}
              </text>

              {/* Pastilles agents positionnées à l'intérieur */}
              {roomAgents.map((ag, idx) => {
                const cols = Math.max(1, Math.min(4, Math.ceil(Math.sqrt(roomAgents.length))));
                const col = idx % cols;
                const row = Math.floor(idx / cols);
                const rows = Math.ceil(roomAgents.length / cols);
                const ax =
                  rx +
                  rw / 2 +
                  (col - (cols - 1) / 2) * Math.min(24, (rw - 24) / Math.max(1, cols));
                const ay =
                  ry +
                  rh * 0.66 +
                  (row - (rows - 1) / 2) * Math.min(20, (rh * 0.42) / Math.max(1, rows));
                const meta = VISUAL_STATE_META[ag.visual_state];
                const agSelected = selectedAgentId === ag.id;

                return (
                  <g
                    key={ag.id}
                    className="cursor-pointer"
                    onClick={() => onSelectAgent(ag.id)}
                  >
                    <title>{`${ag.display_name} — ${meta.label}`}</title>
                    <circle
                      cx={ax}
                      cy={ay}
                      r={agSelected ? 8 : ag.is_lead ? 7 : 5.5}
                      fill={meta.hex}
                      fillOpacity={ag.is_enabled ? 0.95 : 0.5}
                      stroke={agSelected ? "#ffffff" : "#070b14"}
                      strokeWidth={agSelected ? 2.5 : 1.5}
                    />
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function VirtualHqFloorplan2D({
  spaces,
  agents,
  meetingRooms,
  selectedFloor,
  selectedSpaceId,
  selectedAgentId,
  onSelectSpace,
  onSelectAgent,
}: VirtualHqFloorplan2DProps) {
  const floors = selectedFloor === "all" ? [2, 1, 0] : [selectedFloor];

  return (
    <div className="space-y-5" data-testid="virtual-hq-2d-floorplan">
      {floors.map((floor) => {
        const floorSpaces = spaces.filter((s) => s.floor === floor);
        return (
          <section
            key={floor}
            className="nexora-panel space-y-4 rounded-2xl p-4"
            aria-label={FLOOR_TITLES[floor]}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-2">
              <div className="flex items-center gap-2">
                <Building2 className="h-4 w-4 text-nexora-cyan" />
                <h3 className="font-mono text-xs uppercase tracking-wider text-white">
                  {FLOOR_TITLES[floor] ?? `Étage ${floor}`}
                </h3>
              </div>
              <span className="font-mono text-[11px] text-nexora-muted">
                {floorSpaces.length} espace(s)
              </span>
            </div>

            {/* Plan spatial SVG */}
            <FloorSchematicSvg
              floor={floor}
              floorSpaces={floorSpaces}
              agents={agents}
              selectedSpaceId={selectedSpaceId}
              selectedAgentId={selectedAgentId}
              onSelectSpace={onSelectSpace}
              onSelectAgent={onSelectAgent}
            />

            {/* Cartes interactives sans éléments interactifs imbriqués */}
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {floorSpaces.map((space) => {
                const isSelected = selectedSpaceId === space.id;
                const roomAgents = agents.filter((a) => a.assigned_room_id === space.id);
                const meetingInfo = meetingRooms.find((r) => r.room_id === space.id);

                return (
                  <div
                    key={space.id}
                    className={`rounded-xl border p-3.5 text-left transition ${
                      isSelected
                        ? "border-nexora-cyan bg-nexora-cyan/10 shadow-[0_0_16px_rgba(34,211,238,0.18)]"
                        : "border-nexora-border bg-nexora-bg/60 hover:border-white/30"
                    }`}
                    style={{ borderTopWidth: "3px", borderTopColor: space.accent_color }}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => onSelectSpace(space.id)}
                        className="flex-1 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 rounded-lg"
                      >
                        <p className="text-sm font-semibold text-white">{space.name}</p>
                        <p className="mt-0.5 line-clamp-2 text-xs text-nexora-muted">
                          {space.description}
                        </p>
                      </button>
                      {meetingInfo ? (
                        <span
                          className={`shrink-0 rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                            meetingInfo.status === "occupied"
                              ? "border-nexora-amber/40 bg-nexora-amber/15 text-nexora-amber"
                              : "border-nexora-emerald/40 bg-nexora-emerald/15 text-nexora-emerald"
                          }`}
                        >
                          {meetingInfo.status === "occupied" ? "Occupée" : "Disponible"}
                        </span>
                      ) : null}
                    </div>

                    {space.sub_spaces.length > 0 ? (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {space.sub_spaces.map((sub) => (
                          <span
                            key={sub}
                            className="rounded-md border border-nexora-border bg-nexora-panel px-2 py-0.5 font-mono text-[10px] text-nexora-muted"
                          >
                            {sub}
                          </span>
                        ))}
                      </div>
                    ) : null}

                    {roomAgents.length > 0 ? (
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        {roomAgents.map((ag) => {
                          const meta = VISUAL_STATE_META[ag.visual_state];
                          const agSelected = selectedAgentId === ag.id;
                          return (
                            <button
                              key={ag.id}
                              type="button"
                              onClick={() => onSelectAgent(ag.id)}
                              title={`${ag.display_name} — ${meta.label} (${ag.state_reason})`}
                              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[11px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                                agSelected
                                  ? "ring-2 ring-white/70 " + meta.badgeClass
                                  : meta.badgeClass
                              } ${!ag.is_enabled ? "opacity-65" : ""}`}
                            >
                              <span className={`h-2 w-2 rounded-full ${meta.dotClass}`} />
                              <span>{ag.display_name}</span>
                              {!ag.is_enabled ? <Lock className="h-2.5 w-2.5" /> : null}
                            </button>
                          );
                        })}
                      </div>
                    ) : (
                      <div className="mt-3 flex items-center gap-1.5 font-mono text-[11px] text-nexora-muted">
                        <Users className="h-3 w-3" />
                        <span>
                          {meetingInfo?.status === "occupied"
                            ? `${meetingInfo.participants.join(" · ") || "Réunion active"}`
                            : "Aucun agent affecté"}
                        </span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}
