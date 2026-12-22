import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

describe("Phase 4.3 Awa Planning Frontend", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("submits CEO request, displays structured plan & APPROVED skills, and handles CEO approval", async () => {
    const validDraft = {
      id: "draft-1",
      organization_id: "org-1",
      conversation_id: null,
      source_message_id: null,
      created_by_user_id: "u-ceo",
      reviewed_by_user_id: null,
      title: "API REST + Vidéo produit",
      ceo_request: "Concevoir une API REST Python sécurisée puis préparer la vidéo B2B.",
      conversation_context: "",
      status: "PENDING_CEO_APPROVAL",
      request_assessment: "valid",
      planner_mode: "structured_planner",
      ai_gateway_connected: false,
      runtime_used: null,
      tool_permission_policy: "strict",
      auto_execution_enabled: false,
      confidence_score: 0.9,
      overall_complexity: "high",
      targeted_departments: ["development", "audiovisual"],
      objectives: ["Concevoir une API REST Python sécurisée", "Préparer la vidéo B2B"],
      constraints: ["Exigence de sécurité et contrôle d'accès"],
      deliverables: ["Spécification technique et contrats d'API", "Storyboard validé"],
      missing_information: [],
      clarification_questions: [],
      sensitive_actions_detected: [],
      required_competencies: ["backend_api", "video_editing"],
      selected_approved_skills: [
        {
          skill_id: "sk-1",
          slug: "WebDev_API_agy",
          name: "WebDev_API_agy",
          domain: "development",
          category: "Developpement-Web",
          score_total: 92,
          sha256_digest: "sha-api",
          selection_reason: "Domaine 'development' compatible (development), score Skill Manager 92/100.",
        },
      ],
      skill_gaps: [],
      created_mission_ids: [],
      review_reason: "",
      reviewed_at: null,
      created_at: "2026-12-19T06:20:00Z",
      updated_at: "2026-12-19T06:20:00Z",
      analysis: {
        planner_mode: "structured_planner",
        ai_gateway_connected: false,
        request_assessment: "valid",
        confidence_score: 0.9,
        detected_intent: "awa_plan:development+audiovisual",
        targeted_departments: ["development", "audiovisual"],
        objectives: ["Concevoir une API REST Python sécurisée", "Préparer la vidéo B2B"],
        constraints: ["Exigence de sécurité et contrôle d'accès"],
        deliverables: ["Spécification technique et contrats d'API"],
        missing_information: [],
        clarification_questions: [],
        sensitive_actions_detected: [],
        required_competencies: ["backend_api", "video_editing"],
        selected_approved_skills: [],
        skill_gaps: [],
        overall_complexity: "high",
        tool_permission_policy: "strict",
        auto_execution_enabled: false,
        proposed_missions: [
          {
            ref_index: 0,
            title: "Architecture & Développement — Moussa",
            description: "Mission dev",
            objective: "Livrer API REST",
            department_slug: "development",
            assigned_agent_slug: "moussa",
            priority: "high",
            expected_result: "API livrée",
            expected_deliverables: ["API"],
            acceptance_criteria: ["Tests verts"],
            requires_ceo_approval: false,
            approval_reason: null,
            depends_on_indices: [],
            subtasks: [],
            complexity: "high",
            estimated_effort: "1-3j",
            required_competencies: ["backend_api"],
            selected_skills: [],
            constraints: [],
          },
          {
            ref_index: 1,
            title: "Production Audiovisuelle — Fatou",
            description: "Mission vidéo",
            objective: "Produire vidéo B2B",
            department_slug: "audiovisual",
            assigned_agent_slug: "fatou",
            priority: "normal",
            expected_result: "Vidéo prête",
            expected_deliverables: ["Vidéo"],
            acceptance_criteria: ["Export OK"],
            requires_ceo_approval: false,
            approval_reason: null,
            depends_on_indices: [0],
            subtasks: [],
            complexity: "medium",
            estimated_effort: "0.5-1j",
            required_competencies: ["video_editing"],
            selected_skills: [],
            constraints: [],
          },
        ],
        dispatched: false,
      },
    };

    const approvedResponse = {
      draft: {
        ...validDraft,
        status: "APPROVED",
        review_reason: "Plan structuré vérifié et validé par le CEO.",
        created_mission_ids: ["mis-1", "mis-2"],
      },
      created_missions: [
        { id: "mis-1", title: "Architecture & Développement — Moussa", status: "planned" },
        { id: "mis-2", title: "Production Audiovisuelle — Fatou", status: "planned" },
      ],
      projected_skills_count: 1,
      auto_execution_triggered: false,
    };

    let currentItems: Array<Record<string, unknown>> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const headers = { "Content-Type": "application/json" };
      if (url === "/api/awa/analyze") {
        currentItems = [validDraft];
        return new Response(JSON.stringify(validDraft), { status: 201, headers });
      }
      if (url === "/api/awa/drafts/draft-1/approve") {
        currentItems = [approvedResponse.draft];
        return new Response(JSON.stringify(approvedResponse), { status: 200, headers });
      }
      if (url.startsWith("/api/awa/drafts")) {
        return new Response(
          JSON.stringify({
            items: currentItems,
            total: currentItems.length,
            counts_by_status: {
              PENDING_CEO_APPROVAL: currentItems[0]?.status === "PENDING_CEO_APPROVAL" ? 1 : 0,
              APPROVED: currentItems[0]?.status === "APPROVED" ? 1 : 0,
            },
          }),
          { status: 200, headers },
        );
      }
      return new Response("{}", { status: 404, headers });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<AwaPlannerView userEmail="ceo@nexora.dev" />);

    fireEvent.change(screen.getByLabelText("Demande CEO en langage naturel"), {
      target: { value: "Concevoir une API REST Python sécurisée puis préparer la vidéo B2B." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Analyser et générer un brouillon/i }));

    expect(await screen.findByText("WebDev_API_agy")).toBeInTheDocument();
    expect(screen.getByText(/Dépend de : Mission #1/i)).toBeInTheDocument();
    expect(screen.getByText("92/100")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Approuver le brouillon \(CEO\)/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /Confirmer l'approbation CEO/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/awa/drafts/draft-1/approve",
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByRole("status")).toHaveTextContent(/sans exécution automatique/i);
  });

  it("displays clarification questions for ambiguous/incomplete draft and supports CEO rejection", async () => {
    const clarificationDraft = {
      id: "draft-amb",
      organization_id: "org-1",
      conversation_id: null,
      source_message_id: null,
      created_by_user_id: "u-ceo",
      reviewed_by_user_id: null,
      title: "Fais quelque chose",
      ceo_request: "Fais quelque chose",
      conversation_context: "",
      status: "NEEDS_CLARIFICATION",
      request_assessment: "ambiguous",
      planner_mode: "structured_planner",
      ai_gateway_connected: false,
      runtime_used: null,
      tool_permission_policy: "strict",
      auto_execution_enabled: false,
      confidence_score: 0.35,
      overall_complexity: "low",
      targeted_departments: [],
      objectives: [],
      constraints: [],
      deliverables: [],
      missing_information: ["Objectif opérationnel ambigu ou formulations imprécises détectées."],
      clarification_questions: ["Quel livrable concret souhaitez-vous obtenir en priorité ?"],
      sensitive_actions_detected: [],
      required_competencies: [],
      selected_approved_skills: [],
      skill_gaps: [],
      created_mission_ids: [],
      review_reason: "",
      reviewed_at: null,
      created_at: "2026-12-19T06:20:00Z",
      updated_at: "2026-12-19T06:20:00Z",
      analysis: {
        planner_mode: "structured_planner",
        proposed_missions: [],
      },
    };

    const rejectedDraft = { ...clarificationDraft, status: "REJECTED", review_reason: "Doublon" };
    let rejected = false;

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const headers = { "Content-Type": "application/json" };
      if (url === "/api/awa/drafts/draft-amb/reject") {
        rejected = true;
        return new Response(JSON.stringify(rejectedDraft), { status: 200, headers });
      }
      return new Response(
        JSON.stringify({
          items: [rejected ? rejectedDraft : clarificationDraft],
          total: 1,
          counts_by_status: { NEEDS_CLARIFICATION: rejected ? 0 : 1, REJECTED: rejected ? 1 : 0 },
        }),
        { status: 200, headers },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<AwaPlannerView userEmail="ceo@nexora.dev" />);

    expect(
      await screen.findByText(/Quel livrable concret souhaitez-vous obtenir en priorité/i),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Motif de décision CEO/i), {
      target: { value: "Doublon — demande à reformuler." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Classer \/ Refuser/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /Confirmer le refus CEO/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/awa/drafts/draft-amb/reject",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });
});
