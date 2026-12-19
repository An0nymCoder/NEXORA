import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AwaPlannerView } from "@/components/AwaPlannerView";

vi.mock("next/navigation", () => {
  const router = { push: vi.fn(), refresh: vi.fn() };
  return { useRouter: () => router, usePathname: () => "/awa/plans" };
});

class MockEventSource {
  addEventListener() {}
  close() {}
}

const baseDraft = (id: string, conv: string | null, title: string) => ({
  id,
  organization_id: "org-1",
  conversation_id: conv,
  source_message_id: null,
  created_by_user_id: "u",
  reviewed_by_user_id: null,
  title,
  ceo_request: `Demande ${title}`,
  conversation_context: "",
  status: "PENDING_CEO_APPROVAL",
  request_assessment: "valid",
  planner_mode: "antigravity_llm",
  provider_name: "antigravity",
  model_name: "gemini-4-hydrogen-low",
  turn_type: "new_request",
  usage_stats: {},
  ai_gateway_connected: true,
  runtime_used: null,
  tool_permission_policy: "strict",
  auto_execution_enabled: false,
  confidence_score: 0.9,
  overall_complexity: "low",
  targeted_departments: [],
  objectives: [],
  constraints: [],
  deliverables: [],
  missing_information: [],
  clarification_questions: [],
  sensitive_actions_detected: [],
  required_competencies: [],
  selected_approved_skills: [],
  skill_gaps: [],
  created_mission_ids: [],
  review_reason: "",
  reviewed_at: null,
  created_at: "2026-12-19T06:45:00Z",
  updated_at: "2026-12-19T06:45:00Z",
  analysis: { planner_mode: "antigravity_llm", proposed_missions: [] },
});

const conv = (id: string, title: string) => ({
  id,
  title,
  status: "active",
  context_summary: "",
  analysis_state: "idle",
  identified_objectives: [],
  identified_constraints: [],
  missing_information: [],
  planning_context: {},
  message_count: 0,
  drafts_count: 0,
  created_at: "2026-12-19T06:45:00Z",
  updated_at: "2026-12-19T06:45:00Z",
});

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

function installFetch(opts: {
  status?: Record<string, unknown>;
  details: Record<string, () => Response>;
}) {
  const convs = Object.keys(opts.details).map((id) => conv(id, `Conversation ${id}`));
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    void init;
    const url = String(input);
    if (url === "/api/runtime/status") return json({ binary_present: true, runtime_enabled: false });
    if (url === "/api/awa/llm/status") {
      return json({
        provider: "antigravity",
        model: "gemini-4-hydrogen-low",
        effort: "low",
        planning_llm_enabled: false,
        mission_runtime_enabled: false,
        retry_attempts: 2,
        timeout_seconds: 60,
        max_conversation_turns: 12,
        available_providers: ["antigravity", "ollama"],
        ...(opts.status ?? {}),
      });
    }
    if (url === "/api/awa/conversations") return json(convs);
    const m = url.match(/^\/api\/awa\/conversations\/([^/]+)$/);
    if (m && opts.details[m[1]]) return opts.details[m[1]]();
    return json({ items: [], total: 0, counts_by_status: {} });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const detail = (id: string, drafts: ReturnType<typeof baseDraft>[]) => () =>
  json({ conversation: conv(id, `Conversation ${id}`), messages: [], drafts });

async function openConversationMode() {
  render(<AwaPlannerView userEmail="ceo@nexora.dev" />);
  fireEvent.click(await screen.findByRole("button", { name: /Conversation LLM multi-tours/i }));
}

describe("Phase 4.5 — AUD-07 selected draft state across conversations", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("clears the previous draft when switching to a conversation without draft, then shows B's draft", async () => {
    let bHasDraft = false;
    installFetch({
      details: {
        A: detail("A", [baseDraft("dA", "A", "Brouillon A")]),
        B: () =>
          json({
            conversation: conv("B", "Conversation B"),
            messages: [],
            drafts: bHasDraft ? [baseDraft("dB", "B", "Brouillon B")] : [],
          }),
      },
    });
    await openConversationMode();

    fireEvent.click(await screen.findByText("Conversation A"));
    expect(await screen.findByRole("heading", { name: "Brouillon A" })).toBeInTheDocument();

    // A (avec brouillon) -> B (sans brouillon) : aucun résidu de A
    fireEvent.click(screen.getByText("Conversation B"));
    await waitFor(() => {
      expect(screen.queryByRole("heading", { name: "Brouillon A" })).not.toBeInTheDocument();
    });
    expect(
      screen.getByText(/Sélectionnez un brouillon ou soumettez une demande/i),
    ).toBeInTheDocument();

    // B reçoit un brouillon (rechargement) -> affiché
    bHasDraft = true;
    fireEvent.click(screen.getByText("Conversation A"));
    fireEvent.click(screen.getByText("Conversation B"));
    expect(await screen.findByRole("heading", { name: "Brouillon B" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Brouillon A" })).not.toBeInTheDocument();
  });

  it("does not keep the previous conversation's state when the next load fails", async () => {
    installFetch({
      details: {
        A: detail("A", [baseDraft("dA", "A", "Brouillon A")]),
        B: () => json({ detail: "Conversation introuvable." }, 404),
      },
    });
    await openConversationMode();
    fireEvent.click(await screen.findByText("Conversation A"));
    expect(await screen.findByRole("heading", { name: "Brouillon A" })).toBeInTheDocument();

    fireEvent.click(screen.getByText("Conversation B"));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/introuvable/i));
    expect(screen.queryByRole("heading", { name: "Brouillon A" })).not.toBeInTheDocument();
  });

  it("starts a new conversation without inheriting the selected draft", async () => {
    const fetchMock = installFetch({
      details: { A: detail("A", [baseDraft("dA", "A", "Brouillon A")]) },
    });
    const base = fetchMock.getMockImplementation()! as (
      input: RequestInfo | URL,
      init?: RequestInit,
    ) => Promise<Response>;
    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input) === "/api/awa/conversations" && init?.method === "POST") {
        return json(
          { conversation: conv("N", "Nouvelle conv"), messages: [], drafts: [] },
          201,
        );
      }
      return base(input, init);
    });
    await openConversationMode();
    fireEvent.click(await screen.findByText("Conversation A"));
    expect(await screen.findByRole("heading", { name: "Brouillon A" })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Titre de la conversation Awa"), {
      target: { value: "Nouvelle conv" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Démarrer la conversation LLM/i }));
    await waitFor(() => {
      expect(screen.queryByRole("heading", { name: "Brouillon A" })).not.toBeInTheDocument();
    });
  });
});

describe("Phase 4.5 — AUD-08 Awa status banner", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("never renders an unknown cost as 0 USD", async () => {
    installFetch({
      details: {},
      status: {
        monthly_budget_usd: 0,
        monthly_token_limit: 100000,
        budget_protection: "tokens",
        monthly_usage: {
          total_tokens: 350,
          calls_count: 1,
          estimated_cost_usd: null,
          cost_status: "unavailable",
        },
      },
    });
    render(<AwaPlannerView userEmail="ceo@nexora.dev" />);
    const banner = await screen.findByTestId("awa-llm-status");
    expect(banner).toHaveTextContent("antigravity · gemini-4-hydrogen-low · effort low");
    expect(banner).toHaveTextContent("LLM désactivé");
    expect(banner).toHaveTextContent(/350 tok\/mois \/ 100\s?000/);
    expect(banner).toHaveTextContent("coût indisponible");
    expect(banner).not.toHaveTextContent(/0[.,]0+ USD/);
    expect(banner).toHaveTextContent("budget USD non défini");
    expect(banner).toHaveTextContent("limite de tokens");
  });

  it("distinguishes estimated, known, partial and local costs", async () => {
    const cases: Array<[Record<string, unknown>, RegExp]> = [
      [{ estimated_cost_usd: 0.0005, cost_status: "estimated", total_tokens: 1 }, /0\.0005 USD \(estimé\)/],
      [{ estimated_cost_usd: 1.5, cost_status: "known", total_tokens: 1 }, /1\.5000 USD \(connu\)/],
      [{ estimated_cost_usd: 0.2, cost_status: "partial", total_tokens: 1 }, /≥ 0\.2000 USD \(partiel/],
      [{ estimated_cost_usd: 0, cost_status: "local_free", total_tokens: 1 }, /local \(0 USD\)/],
    ];
    for (const [usage, expected] of cases) {
      const { unmount } = (() => {
        installFetch({
          details: {},
          status: {
            monthly_budget_usd: 10,
            budget_protection: "usd",
            monthly_usage: usage,
          },
        });
        return render(<AwaPlannerView userEmail="ceo@nexora.dev" />);
      })();
      const banner = await screen.findByTestId("awa-llm-status");
      await waitFor(() => expect(banner).toHaveTextContent(expected));
      expect(banner).toHaveTextContent("budget 10.00 USD");
      expect(banner).toHaveTextContent("budget USD");
      unmount();
    }
  });
});
