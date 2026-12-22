import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NexoraBureauView } from "@/components/virtual-hq/NexoraBureauView";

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
  spaces: [],
  departments: [],
  agents: [
    {
      id: "ag-awa",
      slug: "awa",
      display_name: "Awa",
      role_title: "Secrétaire Générale · Chief of Staff IA",
      description: "Coordonne les départements",
      department_id: "dept-m",
      department_slug: "management",
      department_name: "Secrétariat Général",
      phase: 1,
      is_lead: true,
      is_enabled: true,
      is_executable: false,
      backend_status: "ready",
      declared_availability: "available",
      visual_state: "AVAILABLE",
      state_reason: "Prête",
      assigned_room_id: "awa-office",
      skills: [],
      permissions: [],
      active_assignments: 0,
      pending_collaborations: 0,
      recent_history: [],
    },
    {
      id: "ag-moussa",
      slug: "moussa",
      display_name: "Moussa",
      role_title: "CTO · Development Lead",
      description: "Pilote la technique",
      department_id: "dept-1",
      department_slug: "development",
      department_name: "Development",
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
      active_assignments: 0,
      pending_collaborations: 0,
      recent_history: [],
    },
  ],
  meeting_rooms: [],
  supervision: {
    missions_total: 2,
    missions_by_status: { approved: 1, draft: 1 },
    missions_awaiting_execution_auth: 1,
    pending_collaborations: 0,
    pending_governance_requests: 1,
    runtime_sessions_active: 0,
    outbox_pending_count: 0,
    outbox_failed_count: 0,
    budget_spent_usd: 0,
    budget_limit_usd: 0,
    enabled_leads: 5,
    disabled_specialists: 18,
  },
  counts_by_visual_state: { AVAILABLE: 2 },
  recent_events: [],
  awa_summary: {
    agent_id: "ag-awa",
    visual_state: "AVAILABLE",
    proposed_drafts_count: 0,
    pending_governance_requests: 1,
    coordinated_missions_count: 2,
  },
};

describe("NEXORA Bureau des agents (isométrique)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    const threads: Record<string, Array<Record<string, unknown>>> = {};

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method ?? "GET").toUpperCase();
        const jsonHeaders = { "Content-Type": "application/json" };

        if (url.includes("/api/virtual-office/overview")) {
          return new Response(JSON.stringify(MOCK_OVERVIEW), { status: 200, headers: jsonHeaders });
        }
        if (url.includes("/api/virtual-office/agents/ag-moussa/messages")) {
          if (method === "POST") {
            const parsed = JSON.parse(String(init?.body ?? "{}")) as { content: string };
            threads["ag-moussa"] = [
              ...(threads["ag-moussa"] ?? []),
              {
                id: "m1",
                sender_type: "ceo",
                content: parsed.content,
                structured_payload: {},
                created_at: "2026-12-22T22:50:00Z",
              },
              {
                id: "m2",
                sender_type: "agent",
                content: "Bien reçu, CEO. Votre message est enregistré dans mon fil de discussion.",
                structured_payload: { llm_invoked: false },
                created_at: "2026-12-22T22:50:01Z",
              },
            ];
          }
          return new Response(
            JSON.stringify({
              conversation_id: "conv-moussa",
              agent_id: "ag-moussa",
              agent_slug: "moussa",
              agent_name: "Moussa",
              is_enabled: true,
              is_executable: false,
              llm_enabled: false,
              runtime_enabled: false,
              mode: "discussion_locked",
              messages: threads["ag-moussa"] ?? [],
            }),
            { status: 200, headers: jsonHeaders },
          );
        }
        return new Response(JSON.stringify({ detail: "Not found" }), {
          status: 404,
          headers: jsonHeaders,
        });
      }),
    );
  });

  it("renders isometric bureau without admin sidebar, toggles phases, and sends real messages to an agent", async () => {
    render(<NexoraBureauView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByRole("img", { name: "Bureau isométrique de NEXORA" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Navigation principale" })).not.toBeInTheDocument();
    expect(screen.getByText(/1 décision\(s\) à valider, 2 projet\(s\) actif\(s\)/i)).toBeInTheDocument();

    // Toggle Phase 1 -> hides specialist robots
    fireEvent.click(screen.getByRole("button", { name: "Phase 1 · 5 agents" }));
    expect(screen.queryByRole("button", { name: "Écrire à Software Analyst" })).not.toBeInTheDocument();

    // Back to Phase 2 -> all 23 slots shown
    fireEvent.click(screen.getByRole("button", { name: "Phase 2 · 23 agents" }));
    expect(screen.getByRole("button", { name: "Écrire à Software Analyst" })).toBeInTheDocument();

    // Click Moussa -> opens modal and sends message
    fireEvent.click(screen.getByRole("button", { name: "Écrire à Moussa" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();

    const input = screen.getByPlaceholderText(/Écris à Moussa/i);
    fireEvent.change(input, { target: { value: "Bonjour Moussa, on prépare le sprint ?" } });
    fireEvent.click(screen.getByRole("button", { name: "Envoyer" }));

    await waitFor(() => {
      expect(screen.getByText("Bonjour Moussa, on prépare le sprint ?")).toBeInTheDocument();
      expect(
        screen.getByText(/Bien reçu, CEO\. Votre message est enregistré/i),
      ).toBeInTheDocument();
    });

    // Escape closes modal
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });
});
