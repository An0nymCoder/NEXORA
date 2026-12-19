import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AwaPlannerView } from "@/components/AwaPlannerView";

vi.mock("next/navigation", () => {
  const router = { push: vi.fn(), refresh: vi.fn() };
  return {
    useRouter: () => router,
    usePathname: () => "/awa/plans",
  };
});

class MockEventSource {
  addEventListener() {}
  close() {}
}

describe("Phase 4.4 Awa Conversational LLM Frontend", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("runs multi-turn LLM conversation, displays clarification & plan, resumes history, and handles errors", async () => {
    const convSummary = {
      id: "conv-llm-1",
      title: "Plateforme SaaS NEXORA",
      status: "active",
      context_summary: "État : clarifying",
      analysis_state: "clarifying",
      identified_objectives: ["Créer plateforme SaaS"],
      identified_constraints: [],
      missing_information: ["Stack backend cible"],
      planning_context: { provider: "antigravity", model: "gemini-4-hydrogen-low" },
      message_count: 2,
      drafts_count: 1,
      created_at: "2026-12-19T06:45:00Z",
      updated_at: "2026-12-19T06:45:00Z",
    };

    const draftClarifying = {
      id: "draft-c1",
      organization_id: "org-1",
      conversation_id: "conv-llm-1",
      source_message_id: "m-2",
      created_by_user_id: "u-ceo",
      reviewed_by_user_id: null,
      title: "Plateforme SaaS NEXORA",
      ceo_request: "Lancer une plateforme SaaS",
      conversation_context: "",
      status: "NEEDS_CLARIFICATION",
      request_assessment: "incomplete",
      planner_mode: "antigravity_llm",
      provider_name: "antigravity",
      model_name: "gemini-4-hydrogen-low",
      turn_type: "new_request",
      usage_stats: { total_tokens: 180 },
      ai_gateway_connected: true,
      runtime_used: "antigravity:gemini-4-hydrogen-low",
      tool_permission_policy: "strict",
      auto_execution_enabled: false,
      confidence_score: 0.45,
      overall_complexity: "low",
      targeted_departments: [],
      objectives: ["Créer plateforme SaaS"],
      constraints: [],
      deliverables: [],
      missing_information: ["Stack backend cible"],
      clarification_questions: ["Quelle stack API privilégier ?"],
      sensitive_actions_detected: [],
      required_competencies: [],
      selected_approved_skills: [],
      skill_gaps: [],
      created_mission_ids: [],
      review_reason: "",
      reviewed_at: null,
      created_at: "2026-12-19T06:45:00Z",
      updated_at: "2026-12-19T06:45:00Z",
      analysis: {
        planner_mode: "antigravity_llm",
        reasoning_explanation: "Besoin de préciser la stack technique.",
        uncertainties: ["Stack non précisée"],
        proposed_missions: [],
      },
    };

    const draftReady = {
      ...draftClarifying,
      id: "draft-c2",
      status: "PENDING_CEO_APPROVAL",
      request_assessment: "valid",
      turn_type: "clarification",
      confidence_score: 0.92,
      overall_complexity: "medium",
      targeted_departments: ["development"],
      clarification_questions: [],
      analysis: {
        planner_mode: "antigravity_llm",
        reasoning_explanation: "FastAPI choisi pour Moussa.",
        uncertainties: [],
        proposed_missions: [
          {
            ref_index: 0,
            title: "API REST FastAPI — Moussa",
            description: "API",
            objective: "Livrer API sécurisée",
            department_slug: "development",
            assigned_agent_slug: "moussa",
            priority: "high",
            expected_result: "API OK",
            expected_deliverables: ["API"],
            acceptance_criteria: ["Tests OK"],
            requires_ceo_approval: false,
            approval_reason: null,
            depends_on_indices: [],
            subtasks: [],
            complexity: "medium",
            estimated_effort: "1-2j",
          },
          {
            ref_index: 1,
            title: "Campagne Produit — Aminata",
            description: "Social media",
            objective: "Annoncer l'API",
            department_slug: "social-media",
            assigned_agent_slug: "aminata",
            priority: "normal",
            expected_result: "Posts prêts",
            expected_deliverables: ["Posts LinkedIn"],
            acceptance_criteria: ["Validation CEO"],
            requires_ceo_approval: true,
            approval_reason: "Publication externe",
            depends_on_indices: [0],
            subtasks: [],
            complexity: "low",
            estimated_effort: "0.5j",
          },
        ],
      },
    };

    const convDetailTurn1 = {
      conversation: convSummary,
      messages: [
        {
          id: "m-1",
          conversation_id: "conv-llm-1",
          sender_type: "ceo",
          sender_user_id: "u-ceo",
          sender_agent_id: null,
          content: "Lancer une plateforme SaaS",
          structured_payload: { turn_type: "new_request" },
          correlation_id: null,
          created_at: "2026-12-19T06:45:00Z",
        },
        {
          id: "m-2",
          conversation_id: "conv-llm-1",
          sender_type: "agent",
          sender_user_id: null,
          sender_agent_id: "ag-awa",
          content: "Quelle stack API privilégier ?",
          structured_payload: {
            turn_type: "new_request",
            reasoning_explanation: "Besoin de préciser la stack technique.",
          },
          correlation_id: null,
          created_at: "2026-12-19T06:45:01Z",
        },
      ],
      drafts: [draftClarifying],
    };

    const convDetailTurn2 = {
      conversation: { ...convSummary, analysis_state: "draft_generated", message_count: 4 },
      messages: [
        ...convDetailTurn1.messages,
        {
          id: "m-3",
          conversation_id: "conv-llm-1",
          sender_type: "ceo",
          sender_user_id: "u-ceo",
          sender_agent_id: null,
          content: "API FastAPI sécurisée.",
          structured_payload: { turn_type: "clarification" },
          correlation_id: null,
          created_at: "2026-12-19T06:45:05Z",
        },
        {
          id: "m-4",
          conversation_id: "conv-llm-1",
          sender_type: "agent",
          sender_user_id: null,
          sender_agent_id: "ag-awa",
          content: "Plan FastAPI généré pour Moussa.",
          structured_payload: {
            turn_type: "clarification",
            reasoning_explanation: "FastAPI choisi pour Moussa.",
          },
          correlation_id: null,
          created_at: "2026-12-19T06:45:06Z",
        },
      ],
      drafts: [draftReady],
    };

    let triggerErrorOnMessage = false;
    let currentDrafts: Array<Record<string, unknown>> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const headers = { "Content-Type": "application/json" };
      if (url === "/api/runtime/status") {
        return new Response(
          JSON.stringify({
            configured_binary_path: "/usr/local/libexec/agy/agy",
            binary_present: true,
            runtime_enabled: false,
            required_tool_permission: "strict",
            max_concurrent_sessions: 2,
            default_timeout_seconds: 60,
            workspaces_root: "var/workspaces",
          }),
          { status: 200, headers },
        );
      }
      if (url === "/api/awa/llm/status") {
        return new Response(
          JSON.stringify({
            provider: "antigravity",
            model: "gemini-4-hydrogen-low",
            effort: "low",
            planning_llm_enabled: false,
            mission_runtime_enabled: false,
            retry_attempts: 2,
            timeout_seconds: 60,
            max_conversation_turns: 12,
            monthly_budget_usd: 0,
            monthly_usage: { total_tokens: 350, calls_count: 2 },
            available_providers: ["antigravity", "ollama"],
          }),
          { status: 200, headers },
        );
      }
      if (url === "/api/awa/conversations" && init?.method === "POST") {
        currentDrafts = [draftClarifying];
        return new Response(JSON.stringify(convDetailTurn1), { status: 201, headers });
      }
      if (url === "/api/awa/conversations") {
        return new Response(JSON.stringify([convSummary]), { status: 200, headers });
      }
      if (url === "/api/awa/conversations/conv-llm-1") {
        return new Response(
          JSON.stringify(currentDrafts[0]?.id === "draft-c2" ? convDetailTurn2 : convDetailTurn1),
          { status: 200, headers },
        );
      }
      if (url === "/api/awa/conversations/conv-llm-1/messages") {
        if (triggerErrorOnMessage) {
          return new Response(
            JSON.stringify({ detail: "La planification LLM Antigravity est désactivée." }),
            { status: 503, headers },
          );
        }
        currentDrafts = [draftReady];
        return new Response(JSON.stringify(convDetailTurn2), { status: 200, headers });
      }
      return new Response(
        JSON.stringify({ items: currentDrafts, total: currentDrafts.length, counts_by_status: {} }),
        { status: 200, headers },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<AwaPlannerView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/antigravity · gemini-4-hydrogen-low/i)).toBeInTheDocument();
    expect(await screen.findByText(/Runtime : agy prêt · verrouillé/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Conversation LLM multi-tours/i }));

    // Start new conversation (Turn 1) -> displays clarification question & quick answer button
    fireEvent.change(screen.getByLabelText("Titre de la conversation Awa"), {
      target: { value: "Plateforme SaaS NEXORA" },
    });
    fireEvent.change(screen.getByLabelText("Message initial pour Awa LLM"), {
      target: { value: "Lancer une plateforme SaaS" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Démarrer la conversation LLM/i }));

    expect((await screen.findAllByText(/Quelle stack API privilégier/i)).length).toBeGreaterThanOrEqual(1);
    fireEvent.click(screen.getByRole("button", { name: /Répondre à cette question/i }));
    expect(
      (screen.getByLabelText("Répondre ou affiner avec Awa") as HTMLTextAreaElement).value,
    ).toContain("Quelle stack API privilégier");

    // Send clarification (Turn 2) -> displays proposed mission draft and 2-wave DAG graph
    fireEvent.change(screen.getByLabelText("Répondre ou affiner avec Awa"), {
      target: { value: "API FastAPI sécurisée." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Envoyer à Awa/i }));

    expect(await screen.findByText(/Graphe des dépendances \(2 vague\(s\) d'exécution\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/API REST FastAPI — Moussa/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/Campagne Produit — Aminata/i).length).toBeGreaterThanOrEqual(1);

    // Error handling when LLM returns 503
    triggerErrorOnMessage = true;
    fireEvent.change(screen.getByLabelText("Répondre ou affiner avec Awa"), {
      target: { value: "Test erreur" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Envoyer à Awa/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/désactivée/i);
    });
  });
});
