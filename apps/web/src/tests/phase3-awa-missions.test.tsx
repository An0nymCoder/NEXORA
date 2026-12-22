import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AwaWorkspaceView } from "@/components/AwaWorkspaceView";
import { MissionsView } from "@/components/MissionsView";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/awa",
}));

class MockEventSource {
  addEventListener() {}
  close() {}
}

describe("Phase 3 Awa & Missions Frontend", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("renders Awa conversation history, sends message, and dispatches proposed plan after confirmation", async () => {
    const convSummary = {
      id: "conv-1",
      title: "Campagne NEXORA",
      status: "active",
      context_summary: "coordination:audiovisual",
      message_count: 2,
      mission_count: 0,
      created_at: "2026-12-18T20:30:00Z",
      updated_at: "2026-12-18T20:30:00Z",
    };

    const convDetail = {
      conversation: convSummary,
      messages: [
        {
          id: "m-1",
          conversation_id: "conv-1",
          sender_type: "ceo",
          sender_user_id: "u-1",
          sender_agent_id: null,
          content: "Prépare une vidéo produit NEXORA.",
          structured_payload: {},
          correlation_id: null,
          created_at: "2026-12-18T20:30:00Z",
        },
        {
          id: "m-2",
          conversation_id: "conv-1",
          sender_type: "agent",
          sender_user_id: null,
          sender_agent_id: "ag-awa",
          content: "Plan structuré proposé : 1 mission(s).",
          structured_payload: {
            planner_mode: "controlled_simulation",
            ai_gateway_connected: false,
            proposed_missions: [
              {
                ref_index: 0,
                title: "Conception et plan de production Audiovisual",
                description: "Brief Fatou",
                objective: "Créer le plan vidéo",
                department_slug: "audiovisual",
                assigned_agent_slug: "fatou",
                priority: "normal",
                expected_result: "Plan vidéo",
                expected_deliverables: ["Concept"],
                acceptance_criteria: ["QC validé"],
                requires_ceo_approval: false,
                approval_reason: null,
                depends_on_indices: [],
                subtasks: [],
              },
            ],
            dispatched: false,
          },
          correlation_id: null,
          created_at: "2026-12-18T20:30:01Z",
        },
      ],
      missions: [],
    };

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/conversations" && !init?.method) {
        return new Response(JSON.stringify([convSummary]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === "/api/conversations/conv-1") {
        return new Response(JSON.stringify(convDetail), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === "/api/conversations/conv-1/dispatch-plan" && init?.method === "POST") {
        return new Response(
          JSON.stringify([
            {
              id: "mis-1",
              title: "Conception et plan de production Audiovisual",
              department_name: "Audiovisual",
              assigned_agent_name: "Fatou",
              status: "planned",
            },
          ]),
          { status: 201, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    render(<AwaWorkspaceView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/Mode rapide · Validation CEO requise/i)).toBeInTheDocument();
    expect(
      await screen.findByText(/Conception et plan de production Audiovisual/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Créer et déléguer ces missions/i }));
    fireEvent.click(await screen.findByRole("button", { name: /^Créer et déléguer$/i }));

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        "/api/conversations/conv-1/dispatch-plan",
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByRole("status")).toHaveTextContent(/1 mission\(s\) créée\(s\)/i);
  });

  it("renders MissionsView real status counters and mission list", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      const headers = { "Content-Type": "application/json" };
      if (url.startsWith("/api/departments")) {
        return new Response(
          JSON.stringify([{ id: "d-1", slug: "development", name: "Development", is_operational: true }]),
          { status: 200, headers },
        );
      }
      if (url.startsWith("/api/agents")) {
        return new Response(
          JSON.stringify([{ id: "ag-moussa", slug: "moussa", display_name: "Moussa", department_slug: "development", is_lead: true, is_enabled: true }]),
          { status: 200, headers },
        );
      }
      return new Response(
        JSON.stringify({
          items: [
            {
              id: "mis-1",
              conversation_id: null,
              parent_mission_id: null,
              department_id: "d-1",
              department_slug: "development",
              department_name: "Development",
              department_color: "#8b7cf6",
              assigned_agent_id: "ag-moussa",
              assigned_agent_slug: "moussa",
              assigned_agent_name: "Moussa",
              delegated_by_agent_slug: "awa",
              title: "Livrer API client",
              description: "API",
              objective: "Construire endpoints REST",
              original_ceo_request: "API",
              priority: "high",
              status: "running",
              expected_result: "Tests OK",
              expected_deliverables: [],
              acceptance_criteria: [],
              execution_summary: "",
              execution_error: null,
              deliverable_refs: [],
              requires_ceo_approval: false,
              approval_notes: "",
              due_at: null,
              started_at: null,
              completed_at: null,
              created_at: "2026-12-18T20:30:00Z",
              updated_at: "2026-12-18T20:30:00Z",
              subtasks_count: 0,
              depends_on_ids: [],
            },
          ],
          total: 1,
          counts_by_status: {
            planned: 0,
            queued: 0,
            awaiting_approval: 0,
            running: 1,
            review: 0,
            completed: 0,
            blocked: 0,
            failed: 0,
          },
        }),
        { status: 200, headers },
      );
    });

    render(<MissionsView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText("Livrer API client")).toBeInTheDocument();
    expect(screen.getByText(/Development → Moussa/i)).toBeInTheDocument();
  });
});
