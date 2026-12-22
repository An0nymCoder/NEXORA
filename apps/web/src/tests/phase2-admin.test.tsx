import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AgentDetailView } from "@/components/AgentDetailView";
import { DepartmentDetailView } from "@/components/DepartmentDetailView";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/organization",
}));

class MockEventSource {
  addEventListener() {}
  close() {}
}

describe("Phase 2 Admin Detail Views", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("displays locked governance rules on AgentDetailView and submits allowed metadata after confirmation", async () => {
    const sampleAgent = {
      id: "agent-1",
      slug: "moussa",
      display_name: "Moussa",
      role_title: "CTO · Development Lead",
      department_id: "dept-1",
      department_slug: "development",
      department_name: "Development",
      department_color: "#8b7cf6",
      department_is_operational: true,
      mission: "Supervise Development.",
      responsibilities: ["Architecture"],
      exclusions: ["Ne déploie pas sans approbation CEO."],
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
    };

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => {
      if (init?.method === "PATCH") {
        return new Response(
          JSON.stringify({ ...sampleAgent, mission: "Mission mise à jour." }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(sampleAgent), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<AgentDetailView agentId="agent-1" userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/Ne déploie pas sans approbation CEO/i)).toBeInTheDocument();
    expect(screen.getByText(/Non exécutable/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Mission/i), {
      target: { value: "Mission mise à jour." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer les métadonnées/i }));

    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Enregistrer$/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(/Fiche agent mise à jour/i);
    expect(fetchSpy).toHaveBeenCalledWith(
      "/api/agents/agent-1",
      expect.objectContaining({ method: "PATCH" }),
    );
  });

  it("displays API conflict error when attempting to delete department with attached agents", async () => {
    const sampleDept = {
      department: {
        id: "dept-1",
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
      lead: null,
      agents: [],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => {
      if (init?.method === "DELETE") {
        return new Response(
          JSON.stringify({ detail: "Suppression bloquée : 5 agent(s) sont encore rattachés." }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(sampleDept), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(<DepartmentDetailView departmentId="dept-1" userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/Département opérationnel/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Supprimer le département/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(dialog.querySelector("button:last-of-type") as HTMLButtonElement);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Suppression bloquée/i);
    });
  });
});
