import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DashboardView } from "@/components/DashboardView";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/dashboard",
}));

class MockEventSource {
  static instances: MockEventSource[] = [];
  url: string;
  listeners: Record<string, Array<(ev: MessageEvent) => void>> = {};
  onerror: ((ev: Event) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, cb: (ev: MessageEvent) => void) {
    this.listeners[type] = this.listeners[type] ?? [];
    this.listeners[type].push(cb);
  }

  emit(type: string, data: unknown) {
    const event = { data: JSON.stringify(data) } as MessageEvent;
    for (const cb of this.listeners[type] ?? []) {
      cb(event);
    }
  }

  close() {}
}

const SAMPLE_OVERVIEW = {
  organization: {
    id: "org-1",
    slug: "nexora",
    name: "NEXORA",
    vision: "Entreprise virtuelle pilotée par des agents IA.",
    status: "active",
    created_at: "2026-12-18T19:00:00Z",
    updated_at: null,
  },
  departments: [
    {
      id: "d-mgmt",
      slug: "management",
      name: "Secrétariat Général",
      mission: "Coordination transversale.",
      color_hex: "#4fd1ff",
      is_operational: false,
      lead_slug: "awa",
      lead_name: "Awa",
      active_agents_count: 1,
      planned_agents_count: 0,
    },
    {
      id: "d-dev",
      slug: "development",
      name: "Development",
      mission: "Apps web et API.",
      color_hex: "#8b7cf6",
      is_operational: true,
      lead_slug: "moussa",
      lead_name: "Moussa",
      active_agents_count: 1,
      planned_agents_count: 4,
    },
  ],
  phase_1_leads: [
    {
      id: "a-awa",
      slug: "awa",
      display_name: "Awa",
      role_title: "Secrétaire Générale · Chief of Staff IA",
      department_id: "d-mgmt",
      department_slug: "management",
      department_name: "Secrétariat Général",
      department_color: "#4fd1ff",
      department_is_operational: false,
      mission: "Coordonne les départements.",
      responsibilities: ["Analyser les demandes"],
      exclusions: ["Ne remplace pas le CEO"],
      governance_rules: { max_autonomous_level: 2 },
      ai_routing: {},
      phase: 1,
      is_lead: true,
      is_enabled: true,
      is_executable: false,
      status: "configured",
      reports_to_slug: "ceo",
      created_at: null,
      updated_at: null,
    },
    {
      id: "a-moussa",
      slug: "moussa",
      display_name: "Moussa",
      role_title: "CTO · Development Lead",
      department_id: "d-dev",
      department_slug: "development",
      department_name: "Development",
      department_color: "#8b7cf6",
      department_is_operational: true,
      mission: "Supervise la technique.",
      responsibilities: ["Architecture"],
      exclusions: ["Pas de déploiement sans CEO"],
      governance_rules: { max_autonomous_level: 3 },
      ai_routing: {},
      phase: 1,
      is_lead: true,
      is_enabled: true,
      is_executable: false,
      status: "configured",
      reports_to_slug: "awa",
      created_at: null,
      updated_at: null,
    },
  ],
  phase_2_specialists: [
    {
      id: "a-spec-1",
      slug: "software-developer",
      display_name: "Software Developer",
      role_title: "Software Developer",
      department_id: "d-dev",
      department_slug: "development",
      department_name: "Development",
      department_color: "#8b7cf6",
      department_is_operational: true,
      mission: "Planifié Phase 2",
      responsibilities: [],
      exclusions: [],
      governance_rules: {},
      ai_routing: {},
      phase: 2,
      is_lead: false,
      is_enabled: false,
      is_executable: false,
      status: "disabled",
      reports_to_slug: "moussa",
      created_at: null,
      updated_at: null,
    },
  ],
  phase_2_specialists_count: 18,
  phase_2_enabled_count: 0,
  active_missions_count: null,
  pending_approvals_count: null,
};

describe("Phase 2 DashboardView hierarchy and SSE", () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("renders CEO, Direction transversale badge on management, operational department, disabled specialist, and refreshes on SSE event", async () => {
    let overviewCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/health")) {
        return new Response(
          JSON.stringify({
            status: "healthy",
            service: "NEXORA",
            environment: "local",
            dependencies: {
              postgresql: { status: "up", latency_ms: 1.2, detail: null },
              redis: { status: "up", latency_ms: 0.4, detail: null },
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/organization/overview")) {
        overviewCalls += 1;
        return new Response(JSON.stringify(SAMPLE_OVERVIEW), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response("{}", { status: 404 });
    });

    render(<DashboardView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/Direction transversale/i)).toBeInTheDocument();
    expect(screen.getByText(/Founder & CEO \(ceo@nexora\.dev\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Awa — Secrétaire Générale/i)).toBeInTheDocument();
    expect(screen.getByText(/Software Developer/i)).toBeInTheDocument();
    expect(screen.getByText(/Département opérationnel/i)).toBeInTheDocument();

    const es = MockEventSource.instances[0];
    expect(es).toBeDefined();

    act(() => {
      es.emit("connected", { status: "connected" });
    });
    expect(screen.getByText("SSE Connecté")).toBeInTheDocument();

    const initialCalls = overviewCalls;
    act(() => {
      es.emit("department.updated", {
        id: "ev-1",
        sequence_id: 42,
        type: "department.updated",
        aggregate_type: "department",
        aggregate_id: "d-dev",
        actor_id: "ceo",
        correlation_id: null,
        payload: { slug: "development" },
        created_at: "2026-12-18T20:30:00Z",
      });
    });

    await waitFor(() => {
      expect(overviewCalls).toBeGreaterThan(initialCalls);
    });
  });
});
