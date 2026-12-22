import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SkillsManagerView } from "@/components/SkillsManagerView";

vi.mock("next/navigation", () => {
  const router = { push: vi.fn(), refresh: vi.fn() };
  return {
    useRouter: () => router,
    usePathname: () => "/skills",
  };
});

class MockEventSource {
  addEventListener() {}
  close() {}
}

describe("Phase 4.2 Skill Manager Frontend", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("renders quarantined/pending skills, inspects static findings, and approves via CEO confirmation", async () => {
    const skillSummary = {
      id: "sk-1",
      slug: "WebDev_API_agy",
      name: "WebDev_API_agy",
      description: "Développement Web — API REST et OpenAPI.",
      domain: "development",
      category: "Developpement-Web",
      tags: ["development", "Developpement-Web"],
      source_group: "Skills/Developpement-Web",
      source_relative_path: "Skills/Developpement-Web/WebDev_API_agy",
      status: "PENDING_REVIEW",
      risk_level: "medium",
      sha256_digest: "abc123def456",
      source_modified_detected: false,
      has_scripts: false,
      script_files: [],
      unknown_metadata_fields: ["required_tools", "required_permissions"],
      score_total: 82,
      score_breakdown: {
        rationale: "Domaine=20/20, Utilité=20/20, Doc=20/20",
        safety_disclaimer: "Approbation humaine explicite du CEO reste obligatoire.",
      },
      compatible_departments: ["development"],
      review_reason: "",
      reviewed_at: null,
      imported_at: "2026-12-19T06:00:00Z",
      last_analyzed_at: "2026-12-19T06:00:00Z",
      created_at: "2026-12-19T06:00:00Z",
      updated_at: "2026-12-19T06:00:00Z",
    };

    const detailPayload = {
      skill: skillSummary,
      declared_metadata: {},
      file_inventory: [{ relative_path: "SKILL.md", size_bytes: 1200, is_script: false }],
      static_analysis: {
        risk_level: "medium",
        summary: "Risque medium — 1 URL détectée.",
        findings: [{ severity: "medium", category: "network_ref", message: "URL externe mentionnée" }],
      },
      instructions_excerpt: "# WebDev_API_agy",
      review_history: [
        {
          id: "hist-1",
          skill_id: "sk-1",
          from_status: "QUARANTINED",
          to_status: "PENDING_REVIEW",
          actor_user_id: "u-ceo",
          reason: "Analyse statique terminée.",
          sha256_at_review: "abc123def456",
          risk_level_at_review: "medium",
          created_at: "2026-12-19T06:00:00Z",
        },
      ],
      import_logs: [],
    };

    const approvedDetail = {
      ...detailPayload,
      skill: { ...skillSummary, status: "APPROVED" },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const jsonHeaders = { "Content-Type": "application/json" };
      if (url.startsWith("/api/skills/sk-1/approve")) {
        return new Response(JSON.stringify(approvedDetail), {
          status: 200,
          headers: jsonHeaders,
        });
      }
      if (url === "/api/skills/sk-1") {
        return new Response(JSON.stringify(detailPayload), {
          status: 200,
          headers: jsonHeaders,
        });
      }
      if (url === "/api/skills/discover") {
        return new Response(
          JSON.stringify({
            external_root: "/home/an0nymcoder/Documents/Skills",
            allowlist_count: 77,
            discovered_count: 77,
            excluded_patterns: [".skill-hunter/**", "**/*_ai/**"],
            items: [],
          }),
          { status: 200, headers: jsonHeaders },
        );
      }
      return new Response(
        JSON.stringify({
          items: [skillSummary],
          total: 1,
          counts_by_status: { PENDING_REVIEW: 1 },
          counts_by_risk: { medium: 1 },
        }),
        { status: 200, headers: jsonHeaders },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<SkillsManagerView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText("WebDev_API_agy")).toBeInTheDocument();
    expect(screen.getAllByText("En validation").length).toBeGreaterThanOrEqual(2);

    fireEvent.click(screen.getByRole("button", { name: /Découvrir le catalogue/i }));
    expect(await screen.findByText(/77 compétence\(s\) autorisée\(s\) découverte\(s\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByText("WebDev_API_agy"));
    expect(await screen.findByText(/82 \/ 100/)).toBeInTheDocument();
    expect(screen.getByText("Score explicable")).toBeInTheDocument();
    expect(screen.getByText(/required_tools, required_permissions/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Approuver \(CEO\)/i }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /Approuver \(CEO\)/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/skills/sk-1/approve",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });
});
