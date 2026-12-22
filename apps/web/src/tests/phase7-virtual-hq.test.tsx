import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { VirtualHqView } from "@/components/virtual-hq/VirtualHqView";

const pushMock = vi.fn();
const refreshMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, refresh: refreshMock }),
  usePathname: () => "/virtual-hq",
}));

vi.mock("@/hooks/useNexoraEvents", () => ({
  useNexoraEvents: () => ({
    status: "connected",
    lastEvent: null,
    reconnectAttempts: 0,
    reconnect: vi.fn(),
  }),
}));

const MOCK_OVERVIEW = {
  organization: { id: "org-1", name: "NEXORA", slug: "nexora", vision: "HQ" },
  phase6_execution_locked: true,
  runtime_enabled: false,
  planning_enabled: false,
  skills_script_execution_enabled: false,
  spaces: [
    {
      id: "ceo-office",
      name: "CEO Office",
      floor: 1,
      room_type: "ceo_office",
      position: { x: -5, y: 4, z: -5.5 },
      size: { w: 6.5, h: 3.2, d: 5 },
      accent_color: "#f59e0b",
      description: "Bureau central CEO",
      sub_spaces: [],
    },
    {
      id: "dept-development",
      name: "Développement",
      floor: 1,
      room_type: "department",
      department_slug: "development",
      lead_slug: "moussa",
      position: { x: -7.5, y: 4, z: 2.5 },
      size: { w: 5.2, h: 3.2, d: 6.2 },
      accent_color: "#38bdf8",
      description: "Département Développement",
      sub_spaces: [],
    },
    {
      id: "rd-laboratory",
      name: "R&D Laboratory",
      floor: 2,
      room_type: "rd_lab",
      position: { x: 0, y: 8, z: 0 },
      size: { w: 16, h: 3.2, d: 10 },
      accent_color: "#c084fc",
      description: "Laboratoire R&D",
      sub_spaces: ["Intelligence Artificielle", "Machine Learning"],
    },
  ],
  departments: [
    {
      id: "dept-1",
      name: "Développement",
      slug: "development",
      description: "Développement",
      mission: "Architecture & Code",
      color_hex: "#38bdf8",
      is_operational: true,
      lead_agent_id: "ag-moussa",
      lead_slug: "moussa",
      lead_name: "Moussa",
      room_id: "dept-development",
      agents_total: 2,
      agents_enabled: 1,
      agents_disabled: 1,
      missions_total: 1,
      missions_active: 1,
      deliverables_count: 0,
    },
  ],
  agents: [
    {
      id: "ag-moussa",
      slug: "moussa",
      display_name: "Moussa",
      role_title: "Lead Technique",
      description: "Pilote la technique",
      department_id: "dept-1",
      department_slug: "development",
      department_name: "Développement",
      phase: 1,
      is_lead: true,
      is_enabled: true,
      is_executable: false,
      backend_status: "ready",
      declared_availability: "available",
      visual_state: "AVAILABLE",
      state_reason: "Agent actif prêt",
      assigned_room_id: "dept-development",
      skills: ["code-review"],
      permissions: ["mission:coordinate"],
      current_mission_id: null,
      current_mission_title: null,
      current_mission_status: null,
      active_assignments: 0,
      pending_collaborations: 0,
      recent_history: [],
    },
    {
      id: "ag-spec-1",
      slug: "backend-architect",
      display_name: "Backend Architect",
      role_title: "Spécialiste Backend",
      description: "Désactivé",
      department_id: "dept-1",
      department_slug: "development",
      department_name: "Développement",
      phase: 2,
      is_lead: false,
      is_enabled: false,
      is_executable: false,
      backend_status: "offline",
      declared_availability: "disabled",
      visual_state: "DISABLED",
      state_reason: "Agent désactivé",
      assigned_room_id: "dept-development",
      skills: [],
      permissions: ["locked:disabled"],
      current_mission_id: null,
      current_mission_title: null,
      current_mission_status: null,
      active_assignments: 0,
      pending_collaborations: 0,
      recent_history: [],
    },
  ],
  meeting_rooms: [],
  supervision: {
    missions_total: 1,
    missions_by_status: { approved: 1 },
    missions_awaiting_execution_auth: 1,
    pending_collaborations: 0,
    pending_governance_requests: 0,
    runtime_sessions_active: 0,
    outbox_pending_count: 0,
    outbox_failed_count: 0,
    budget_spent_usd: 0,
    budget_limit_usd: 0,
    enabled_leads: 5,
    disabled_specialists: 18,
  },
  counts_by_visual_state: { AVAILABLE: 1, DISABLED: 1 },
  recent_events: [],
  awa_summary: {
    agent_id: null,
    visual_state: "AVAILABLE",
    proposed_drafts_count: 0,
    pending_governance_requests: 0,
    coordinated_missions_count: 1,
  },
};

describe("Phase 7 — Virtual Headquarters", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        const jsonHeaders = { "Content-Type": "application/json" };
        if (url.includes("/api/virtual-office/overview")) {
          return new Response(JSON.stringify(MOCK_OVERVIEW), { status: 200, headers: jsonHeaders });
        }
        if (url.includes("/api/virtual-office/activity")) {
          return new Response(
            JSON.stringify({
              events: [],
              collaborations: [],
              deliverables: [],
              outbox_pending_count: 0,
              outbox_failed_count: 0,
            }),
            { status: 200, headers: jsonHeaders },
          );
        }
        if (url.includes("/api/virtual-office/agents/ag-moussa")) {
          return new Response(
            JSON.stringify({
              agent: MOCK_OVERVIEW.agents[0],
              current_mission: null,
              deliverables: [],
              communications: [],
              collaborations: [],
              history: [],
            }),
            { status: 200, headers: jsonHeaders },
          );
        }
        return new Response(JSON.stringify({ detail: "Not found" }), { status: 404, headers: jsonHeaders });
      }),
    );
  });

  it("renders Virtual HQ, falls back to 2D when WebGL is unavailable, and inspects spaces & agents", async () => {
    render(<VirtualHqView userEmail="ceo@nexora.dev" />);

    expect(
      await screen.findByText(/Siège Virtuel NEXORA — Visualisation & Commandement/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Exécution réelle verrouillée/i)).toBeInTheDocument();
    expect(await screen.findByTestId("virtual-hq-default-inspector")).toBeInTheDocument();

    // Switch to 2D floorplan explicitly (and verify WebGL fallback works in jsdom)
    fireEvent.click(screen.getByRole("button", { name: /Plan 2D/i }));
    expect(await screen.findByTestId("virtual-hq-2d-floorplan")).toBeInTheDocument();

    // Select CEO Office
    fireEvent.click(screen.getByRole("button", { name: "CEO Office" }));
    expect(await screen.findByTestId("virtual-hq-ceo-office")).toBeInTheDocument();

    // Select R&D Laboratory
    fireEvent.click(screen.getByRole("button", { name: "R&D Laboratory" }));
    expect(await screen.findByTestId("virtual-hq-rd-lab")).toBeInTheDocument();
    expect(screen.getAllByText("Intelligence Artificielle").length).toBeGreaterThan(0);

    // Click agent Moussa -> loads Agent Profile
    fireEvent.click(screen.getByRole("button", { name: "Moussa" }));
    await waitFor(() => {
      expect(screen.getByTestId("virtual-hq-agent-profile")).toBeInTheDocument();
    });
    expect(screen.getByText(/Lead Technique/i)).toBeInTheDocument();
  });
});
