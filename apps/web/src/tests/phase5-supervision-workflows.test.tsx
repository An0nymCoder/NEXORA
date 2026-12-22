import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SupervisionView } from "@/components/SupervisionView";
import { WorkflowsView } from "@/components/WorkflowsView";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/supervision",
}));

class MockEventSource {
  addEventListener() {}
  close() {}
}

const jsonHeaders = { "Content-Type": "application/json" };

describe("Phase 5 Supervision & Workflows Frontend", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("supervises orchestration waves, assigns delegates and recomputes deterministically", async () => {
    const overview = {
      organization_id: "org-1",
      missions_total: 3,
      missions_by_status: { planned: 3 },
      missions_preparing: 2,
      missions_awaiting_validation: 0,
      missions_blocked: 1,
      missions_ready_for_execution: 1,
      orchestrations_total: 1,
      orchestrations_by_status: { BLOCKED: 1 },
      workflows_total: 1,
      workflows_by_status: { BLOCKED: 1 },
      active_assignments: 1,
      enabled_leads: 5,
      disabled_specialists: 18,
      pending_collaborations: 0,
      pending_governance_requests: 1,
      recent_events: [],
      counts_by_status_meta: { orchestration_tasks: { READY: 1, BLOCKED: 2 } },
    };

    const agent = {
      id: "ag-moussa",
      slug: "moussa",
      display_name: "Moussa",
      role_title: "Responsable Development",
      department_id: "dept-dev",
      department_slug: "development",
      department_name: "Development",
      is_lead: true,
      is_enabled: true,
      phase: 1,
      declared_availability: "configured",
      responsibilities: ["Préparer les missions"],
      assigned_missions_count: 2,
      active_assignments_count: 1,
      pending_incoming_requests: 0,
      unread_messages_count: 1,
      recent_activity: [],
    };

    const agents = {
      active_leads: [agent],
      disabled_specialists_count: 18,
      disabled_specialists_enabled_count: 0,
      note: "18 spécialistes Phase 2 restent désactivés.",
    };

    const detail = {
      id: "orch-1",
      organization_id: "org-1",
      mission_id: "mis-1",
      mission_title: "Mission Orchestration",
      mission_status: "planned",
      status: "BLOCKED",
      strategy: "dependency_wave",
      idempotency_key: null,
      created_by_user_id: "user-ceo",
      task_count: 3,
      ready_count: 1,
      blocked_count: 2,
      pending_assignment_count: 0,
      awaiting_approval_count: 0,
      completed_count: 0,
      cancelled_count: 0,
      failed_count: 0,
      workflow_instance_id: "wf-1",
      idempotent_replay: false,
      last_evaluated_at: "2026-12-19T10:00:00Z",
      created_at: "2026-12-19T10:00:00Z",
      updated_at: "2026-12-19T10:00:00Z",
      tasks: [
        {
          id: "task-1",
          orchestration_id: "orch-1",
          mission_id: "mis-1",
          mission_title: "Mission Orchestration",
          mission_status: "planned",
          mission_priority: "normal",
          status: "READY",
          previous_status: null,
          assigned_agent_id: "ag-moussa",
          assigned_agent_slug: "moussa",
          assigned_agent_name: "Moussa",
          wave: 1,
          is_parallel: false,
          dependency_ids: [],
          external_dependency_ids: [],
          blocked_reason: "",
          requires_ceo_approval: false,
          ready_at: "2026-12-19T10:00:00Z",
          prepared_at: "2026-12-19T10:00:00Z",
        },
        {
          id: "task-2",
          orchestration_id: "orch-1",
          mission_id: "mis-2",
          mission_title: "Tâche dépendante",
          mission_status: "planned",
          mission_priority: "normal",
          status: "BLOCKED",
          previous_status: "PENDING_ASSIGNMENT",
          assigned_agent_id: "ag-fatou",
          assigned_agent_slug: "fatou",
          assigned_agent_name: "Fatou",
          wave: 2,
          is_parallel: true,
          dependency_ids: ["mis-1"],
          external_dependency_ids: [],
          blocked_reason: "1 dépendance(s) non satisfaite(s).",
          requires_ceo_approval: true,
          ready_at: null,
          prepared_at: null,
        },
      ],
    };

    const list = {
      items: [
        {
          ...detail,
          tasks: undefined,
        },
      ],
      total: 1,
      page: 1,
      page_size: 25,
    };

    const assignments = {
      items: [
        {
          id: "as-1",
          organization_id: "org-1",
          mission_id: "mis-1",
          mission_title: "Mission Orchestration",
          orchestration_task_id: "task-1",
          agent_id: "ag-moussa",
          agent_slug: "moussa",
          agent_name: "Moussa",
          department_id: "dept-dev",
          department_slug: "development",
          status: "ACTIVE",
          reason: "Attribution initiale Awa / plan approuvé.",
          assigned_by_user_id: "user-ceo",
          assigned_by_agent_id: null,
          idempotency_key: null,
          created_at: "2026-12-19T10:00:00Z",
          ended_at: null,
        },
      ],
      total: 1,
      page: 1,
      page_size: 25,
    };

    const missions = {
      items: [
        {
          id: "mis-1",
          title: "Mission Orchestration",
          status: "planned",
          assigned_agent_slug: "moussa",
        },
      ],
      total: 1,
      counts_by_status: { planned: 1 },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url === "/api/supervision/overview") {
        return new Response(JSON.stringify(overview), { status: 200, headers: jsonHeaders });
      }
      if (url === "/api/supervision/agents") {
        return new Response(JSON.stringify(agents), { status: 200, headers: jsonHeaders });
      }
      if (url === "/api/missions") {
        return new Response(JSON.stringify(missions), { status: 200, headers: jsonHeaders });
      }
      if (url === "/api/orchestrations" && method === "GET") {
        return new Response(JSON.stringify(list), { status: 200, headers: jsonHeaders });
      }
      if (url === "/api/orchestrations" && method === "POST") {
        return new Response(JSON.stringify(detail), { status: 200, headers: jsonHeaders });
      }
      if (url === "/api/orchestrations/orch-1" && method === "GET") {
        return new Response(JSON.stringify(detail), { status: 200, headers: jsonHeaders });
      }
      if (url === "/api/orchestrations/orch-1/recompute" && method === "POST") {
        return new Response(
          JSON.stringify({ ...detail, status: "READY", ready_count: 2 }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/assignments" && method === "GET") {
        return new Response(JSON.stringify(assignments), { status: 200, headers: jsonHeaders });
      }
      if (url === "/api/assignments" && method === "POST") {
        return new Response(JSON.stringify(assignments.items[0]), {
          status: 201,
          headers: jsonHeaders,
        });
      }
      if (url === "/api/assignments/as-1/cancel" && method === "POST") {
        return new Response(
          JSON.stringify({ ...assignments.items[0], status: "CANCELLED" }),
          { status: 200, headers: jsonHeaders },
        );
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SupervisionView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/Supervision opérationnelle/i)).toBeInTheDocument();
    expect(await screen.findByText("Moussa")).toBeInTheDocument();

    const orchButton = await screen.findByRole("button", {
      name: /Mission Orchestration.*Bloquée/i,
    });
    fireEvent.click(orchButton);
    expect(await screen.findByText("Tâche dépendante")).toBeInTheDocument();
    expect(screen.getByText(/1 dépendance\(s\) non satisfaite\(s\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Orchestrer/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/orchestrations",
        expect.objectContaining({ method: "POST" }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Recalculer/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/orchestrations/orch-1/recompute",
        expect.objectContaining({ method: "POST" }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Attribuer \/ Réattribuer/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/assignments",
        expect.objectContaining({ method: "POST" }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /^Annuler$/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/assignments/as-1/cancel",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("displays workflow steps/transitions and records a preparation transition", async () => {
    const summary = {
      id: "wf-1",
      organization_id: "org-1",
      definition_id: "def-1",
      mission_id: "mis-1",
      mission_title: "Mission Campagne",
      orchestration_id: "orch-1",
      name: "Workflow Campagne",
      strategy: "dependency_wave",
      version: 1,
      status: "BLOCKED",
      current_wave: 1,
      step_count: 2,
      ready_steps: 1,
      blocked_steps: 1,
      created_at: "2026-12-19T10:00:00Z",
      updated_at: "2026-12-19T10:00:00Z",
    };

    const detail = {
      ...summary,
      steps: [
        {
          id: "step-1",
          workflow_instance_id: "wf-1",
          mission_id: "mis-1",
          mission_title: "Mission Campagne",
          orchestration_task_id: "task-1",
          step_key: "step-1",
          sequence: 1,
          wave: 1,
          is_parallel: false,
          status: "READY",
          depends_on_step_ids: [],
          assigned_agent_slug: "moussa",
        },
        {
          id: "step-2",
          workflow_instance_id: "wf-1",
          mission_id: "mis-2",
          mission_title: "Étape parallèle",
          orchestration_task_id: "task-2",
          step_key: "step-2",
          sequence: 2,
          wave: 2,
          is_parallel: true,
          status: "BLOCKED",
          depends_on_step_ids: ["mis-1"],
          assigned_agent_slug: "fatou",
        },
      ],
      transitions: [
        {
          id: "tr-1",
          workflow_instance_id: "wf-1",
          workflow_step_id: "step-2",
          from_status: "PENDING_ASSIGNMENT",
          to_status: "BLOCKED",
          trigger: "orchestration_initialized",
          reason: "Dépendances en attente.",
          actor_user_id: "user-ceo",
          idempotency_key: null,
          details: {},
          created_at: "2026-12-19T10:00:00Z",
        },
      ],
    };

    const transitionResponse = {
      workflow: {
        ...detail,
        steps: detail.steps.map((s) =>
          s.id === "step-1" ? { ...s, status: "ASSIGNED" } : s,
        ),
      },
      transition: {
        id: "tr-2",
        workflow_instance_id: "wf-1",
        workflow_step_id: "step-1",
        from_status: "READY",
        to_status: "ASSIGNED",
        trigger: "manual_preparation_transition",
        reason: "Préparation validée.",
        actor_user_id: "user-ceo",
        idempotency_key: null,
        details: {},
        created_at: "2026-12-19T10:01:00Z",
      },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url === "/api/workflows" && method === "GET") {
        return new Response(JSON.stringify({ items: [summary], total: 1, page: 1, page_size: 25 }), {
          status: 200,
          headers: jsonHeaders,
        });
      }
      if (url === "/api/workflows/wf-1" && method === "GET") {
        return new Response(JSON.stringify(detail), { status: 200, headers: jsonHeaders });
      }
      if (url === "/api/workflows/wf-1/steps/step-1/transition" && method === "POST") {
        return new Response(JSON.stringify(transitionResponse), {
          status: 200,
          headers: jsonHeaders,
        });
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<WorkflowsView userEmail="ceo@nexora.dev" />);

    const wfButton = await screen.findByRole("button", { name: /Workflow Campagne/i });
    fireEvent.click(wfButton);
    expect(
      await screen.findByText(
        (_content, element) =>
          element?.tagName === "SPAN" &&
          (element.textContent ?? "").includes("Étape parallèle"),
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        (_content, element) =>
          element?.tagName === "SPAN" &&
          (element.textContent ?? "").includes("Vague 2") &&
          (element.textContent ?? "").includes("parallèle"),
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/Historique \(1\)/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Statut cible de préparation"), {
      target: { value: "ASSIGNED" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Appliquer la transition/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/workflows/wf-1/steps/step-1/transition",
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByRole("status")).toHaveTextContent(/Prête → Attribuée/i);
  });

  it("renders recent events with labels, actors, missions, highlights critical ones and isolates foreign orgs", async () => {
    const overview = {
      organization_id: "org-nexora",
      missions_total: 1,
      missions_by_status: { planned: 1 },
      missions_preparing: 1,
      missions_awaiting_validation: 0,
      missions_blocked: 0,
      missions_ready_for_execution: 1,
      orchestrations_total: 1,
      orchestrations_by_status: { READY: 1 },
      workflows_total: 1,
      workflows_by_status: { READY: 1 },
      active_assignments: 1,
      enabled_leads: 5,
      disabled_specialists: 18,
      pending_collaborations: 0,
      pending_governance_requests: 1,
      recent_events: [
        {
          id: "ev-1",
          sequence_id: 42,
          type: "governance.approval_required",
          aggregate_type: "governance_request",
          aggregate_id: "gov-42",
          organization_id: "org-nexora",
          actor_id: "user-ceo-12345",
          correlation_id: "corr-1",
          payload: {
            mission_id: "mis-11112222-aaaa",
            requester_agent_slug: "moussa",
          },
          created_at: "2026-12-20T10:15:30Z",
        },
        {
          id: "ev-2",
          sequence_id: 43,
          type: "task.ready",
          aggregate_type: "orchestration_task",
          aggregate_id: "task-43",
          organization_id: "org-nexora",
          actor_id: "user-ceo-12345",
          correlation_id: "corr-2",
          payload: {
            mission_id: "mis-33334444-bbbb",
            agent_slug: "fatou",
          },
          created_at: "2026-12-20T10:16:00Z",
        },
        {
          id: "ev-foreign",
          sequence_id: 44,
          type: "agent.message.created",
          aggregate_type: "agent_message",
          aggregate_id: "msg-foreign",
          organization_id: "org-other",
          actor_id: "user-other",
          correlation_id: "corr-3",
          payload: { mission_id: "mis-foreign" },
          created_at: "2026-12-20T10:17:00Z",
        },
      ],
      counts_by_status_meta: {},
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/supervision/overview") {
          return new Response(JSON.stringify(overview), { status: 200, headers: jsonHeaders });
        }
        if (url === "/api/supervision/agents") {
          return new Response(
            JSON.stringify({
              active_leads: [],
              disabled_specialists_count: 18,
              disabled_specialists_enabled_count: 0,
              note: "18 spécialistes désactivés.",
            }),
            { status: 200, headers: jsonHeaders },
          );
        }
        if (url === "/api/orchestrations") {
          return new Response(
            JSON.stringify({ items: [], total: 0, page: 1, page_size: 25 }),
            { status: 200, headers: jsonHeaders },
          );
        }
        if (url === "/api/assignments") {
          return new Response(
            JSON.stringify({ items: [], total: 0, page: 1, page_size: 25 }),
            { status: 200, headers: jsonHeaders },
          );
        }
        if (url === "/api/missions") {
          return new Response(
            JSON.stringify({ items: [], total: 0, counts_by_status: {} }),
            { status: 200, headers: jsonHeaders },
          );
        }
        return new Response("{}", { status: 404 });
      }),
    );

    render(<SupervisionView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/Événements récents \(2\)/i)).toBeInTheDocument();
    expect(screen.getByText("Approbation CEO requise")).toBeInTheDocument();
    expect(screen.getByLabelText("Événement important")).toBeInTheDocument();
    expect(screen.getByText("Tâche prête")).toBeInTheDocument();
    expect(screen.getByText(/Acteur : moussa/i)).toBeInTheDocument();
    expect(screen.getByText(/Acteur : fatou/i)).toBeInTheDocument();
    expect(screen.getByText(/Mission : mis-1111/i)).toBeInTheDocument();
    expect(screen.queryByText("agent.message.created")).not.toBeInTheDocument();
    expect(screen.queryByText(/mis-fore/i)).not.toBeInTheDocument();
  });

  it("shows empty and error states for recent events", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/supervision/overview") {
          return new Response(
            JSON.stringify({
              organization_id: "org-nexora",
              missions_total: 0,
              missions_by_status: {},
              missions_preparing: 0,
              missions_awaiting_validation: 0,
              missions_blocked: 0,
              missions_ready_for_execution: 0,
              orchestrations_total: 0,
              orchestrations_by_status: {},
              workflows_total: 0,
              workflows_by_status: {},
              active_assignments: 0,
              enabled_leads: 5,
              disabled_specialists: 18,
              pending_collaborations: 0,
              pending_governance_requests: 0,
              recent_events: [],
              counts_by_status_meta: {},
            }),
            { status: 200, headers: jsonHeaders },
          );
        }
        if (url === "/api/supervision/agents") {
          return new Response(
            JSON.stringify({
              active_leads: [],
              disabled_specialists_count: 18,
              disabled_specialists_enabled_count: 0,
              note: "18 spécialistes désactivés.",
            }),
            { status: 200, headers: jsonHeaders },
          );
        }
        if (url === "/api/orchestrations" || url === "/api/assignments") {
          return new Response(
            JSON.stringify({ items: [], total: 0, page: 1, page_size: 25 }),
            { status: 200, headers: jsonHeaders },
          );
        }
        if (url === "/api/missions") {
          return new Response(
            JSON.stringify({ items: [], total: 0, counts_by_status: {} }),
            { status: 200, headers: jsonHeaders },
          );
        }
        return new Response("{}", { status: 404 });
      }),
    );

    const { unmount } = render(<SupervisionView userEmail="ceo@nexora.dev" />);
    expect(
      await screen.findByText(/Aucun événement récent enregistré pour cette organisation/i),
    ).toBeInTheDocument();
    unmount();

    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ detail: "Accès refusé." }), {
          status: 403,
          headers: jsonHeaders,
        }),
      ),
    );
    render(<SupervisionView userEmail="member@nexora.dev" />);
    expect(
      await screen.findByText(/Impossible de charger les événements récents/i),
    ).toBeInTheDocument();
  });
});
