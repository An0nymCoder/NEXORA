import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ExecutionConsoleView } from "@/components/ExecutionConsoleView";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/execution",
}));

vi.mock("@/hooks/useNexoraEvents", () => ({
  useNexoraEvents: () => ({ status: "connected", reconnect: vi.fn() }),
}));

const MISSION_ID = "11111111-1111-1111-1111-111111111111";
const DELIV_ID = "22222222-2222-2222-2222-222222222222";

describe("ExecutionConsoleView NexoraDoc & Docker Sandbox", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  it("displays Docker sandbox status, Lot 1 agents, NexoraDoc card, and syncs failed deliverable", async () => {
    const deliverables = [
      {
        id: DELIV_ID,
        organization_id: "org-1",
        mission_id: MISSION_ID,
        produced_by_agent_id: null,
        deliverable_type: "document",
        title: "Cahier des charges",
        content_summary: "Version initiale",
        resource_uri: null,
        payload_json: {
          storage: {
            backend: "local_rclone",
            relative_path: "nexora/missions/m1/cahier.md",
            size_bytes: 2048,
            sync_status: "sync_failed",
            sync_error: "Réseau temporairement indisponible",
          },
        },
        sha256_digest: "abcdef1234567890",
        validation_status: "pending_validation",
        validated_by_user_id: null,
        validated_at: null,
        created_at: "2026-12-22T22:00:00Z",
      },
    ];

    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url === "/api/runtime/status") {
        return new Response(
          JSON.stringify({
            configured_binary_path: "/usr/local/libexec/agy/agy",
            binary_present: true,
            runtime_enabled: false,
            required_tool_permission: "strict",
            max_concurrent_sessions: 2,
            default_timeout_seconds: 60,
            workspaces_root: "workspaces",
            sandbox_mode: "docker",
            docker_image: "nexora-runtime-sandbox:local",
            sandbox_network_mode: "none",
            docker_available: true,
            sandbox_image_present: true,
            seccomp_profile_present: true,
            cgroup_v2_available: true,
            lot_1_agents: [
              "awa",
              "moussa",
              "software-analyst",
              "software-developer",
              "qa-engineer",
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url === "/api/execution/storage/status") {
        return new Response(
          JSON.stringify({
            backend: "local_rclone",
            local_root: "/home/an0nymcoder/Documents/NexoraDoc",
            local_root_exists: true,
            local_root_writable: true,
            rclone_available: true,
            rclone_sync_enabled: true,
            rclone_remote_name: "gdrive",
            rclone_remote: "gdrive:Documents/NexoraDoc",
            max_file_bytes: 26214400,
            api_upload_max_bytes: 1048576,
            sync_mode: "copyto_non_destructive",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.startsWith("/api/runtime/sessions")) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === "/api/missions") {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: MISSION_ID,
                title: "Pipeline Développement",
                department_name: "Développement",
                assigned_agent_name: "Moussa",
                status: "draft",
              },
            ],
            total: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url === "/api/events/outbox/metrics") {
        return new Response(
          JSON.stringify({
            pending_count: 0,
            published_count: 5,
            failed_count: 0,
            oldest_pending_age_seconds: 0,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.startsWith("/api/events/outbox/pending")) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === `/api/execution/missions/${MISSION_ID}/deliverables` && method === "GET") {
        return new Response(JSON.stringify(deliverables), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url === `/api/execution/deliverables/${DELIV_ID}/sync-drive` && method === "POST") {
        return new Response(
          JSON.stringify({
            deliverable_id: DELIV_ID,
            sync_status: "synced",
            sync_error: null,
            synced_at: "2026-12-22T22:40:00Z",
            rclone_remote_path: "gdrive:Documents/NexoraDoc/nexora/missions/m1/cahier.md",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (
        url === `/api/execution/missions/${MISSION_ID}/deliverables/store` &&
        method === "POST"
      ) {
        return new Response(
          JSON.stringify({
            ...deliverables[0],
            id: "33333333-3333-3333-3333-333333333333",
            title: "Note technique",
            payload_json: {
              storage: {
                backend: "local_rclone",
                relative_path: "nexora/missions/m1/note.md",
                size_bytes: 42,
                sync_status: "synced",
              },
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ detail: `Unexpected ${url}` }), { status: 404 });
    });

    render(<ExecutionConsoleView userEmail="ceo@nexora.local" />);

    expect(await screen.findByText(/Sandbox : docker/i)).toBeInTheDocument();
    expect(screen.getByText(/Lot 1 prêt \(verrouillé\)/i)).toBeInTheDocument();
    expect(screen.getByText(/NexoraDoc \(Local \+ rclone\)/i)).toBeInTheDocument();
    expect(screen.getByText("gdrive:Documents/NexoraDoc · mode : copyto_non_destructive · max API : 1.00 Mo")).toBeInTheDocument();
    expect(await screen.findByText("Cahier des charges")).toBeInTheDocument();
    expect(screen.getByText("Échec sync Drive")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Valider" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Rejeter" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Synchroniser Drive" }));
    await waitFor(() => {
      expect(
        screen.getByText(/Livrable copié vers Google Drive \(NexoraDoc\)/i),
      ).toBeInTheDocument();
    });

    fireEvent.change(screen.getByPlaceholderText("Titre du livrable"), {
      target: { value: "Note technique" },
    });
    fireEvent.change(screen.getByPlaceholderText(/Ou saisissez directement le contenu/i), {
      target: { value: "# Note\nOK" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Déposer" }));

    await waitFor(() => {
      expect(
        screen.getByText(/Livrable enregistré dans NexoraDoc et copié sur Google Drive/i),
      ).toBeInTheDocument();
    });
  });
});
