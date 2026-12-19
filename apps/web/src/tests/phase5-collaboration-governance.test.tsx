import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CollaborationView } from "@/components/CollaborationView";
import { GovernanceView } from "@/components/GovernanceView";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/collaboration",
}));

class MockEventSource {
  addEventListener() {}
  close() {}
}

const jsonHeaders = { "Content-Type": "application/json" };

const missionFixture = {
  id: "mis-1",
  title: "Mission Collaboration",
  status: "planned",
  assigned_agent_slug: "awa",
};

describe("Phase 5 Collaboration & Gouvernance Frontend", () => {
  beforeEach(() => {
    vi.stubGlobal("EventSource", MockEventSource);
    vi.restoreAllMocks();
  });

  it("sends structured messages, rejects forbidden payloads, reads messages and answers collaboration", async () => {
    const message = {
      id: "msg-1",
      organization_id: "org-1",
      mission_id: "mis-1",
      subtask_id: null,
      sender_agent_id: "ag-awa",
      sender_agent_slug: "awa",
      sender_user_id: "user-ceo",
      recipient_agent_id: "ag-moussa",
      recipient_agent_slug: "moussa",
      recipient_user_id: null,
      message_type: "INFORMATION_REQUEST",
      content: "Merci de préparer le cadrage API (information seulement).",
      structured_payload: { priority: "normal" },
      status: "SENT",
      thread_key: "direct:awa:moussa",
      correlation_id: null,
      reply_to_message_id: null,
      read_at: null,
      idempotency_key: null,
      created_at: "2026-12-19T10:00:00Z",
    };

    const collaboration = {
      id: "collab-1",
      organization_id: "org-1",
      mission_id: "mis-1",
      mission_title: "Mission Collaboration",
      requester_agent_id: "ag-awa",
      requester_agent_slug: "awa",
      requester_agent_name: "Awa",
      target_agent_id: "ag-moussa",
      target_agent_slug: "moussa",
      target_agent_name: "Moussa",
      request_message_id: "msg-req",
      response_message_id: null,
      status: "PENDING",
      approval_status: "PENDING",
      requires_ceo_approval: true,
      scope: "Préparer le cadrage conjoint de la mission.",
      requested_by_user_id: "user-ceo",
      decided_by_user_id: null,
      decision_reason: "",
      governance_request_id: "gov-collab-1",
      responded_at: null,
      expires_at: null,
      created_at: "2026-12-19T10:00:00Z",
      updated_at: "2026-12-19T10:00:00Z",
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url === "/api/missions") {
        return new Response(
          JSON.stringify({
            items: [missionFixture],
            total: 1,
            counts_by_status: { planned: 1 },
          }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/messages" && method === "GET") {
        return new Response(
          JSON.stringify({ items: [message], total: 1, page: 1, page_size: 25, unread_count: 1 }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/messages/conversations") {
        return new Response(
          JSON.stringify({
            items: [
              {
                thread_key: "direct:awa:moussa",
                mission_id: "mis-1",
                message_count: 1,
                last_message_at: "2026-12-19T10:00:00Z",
                unread_count: 1,
                last_message: message,
              },
            ],
            total: 1,
          }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/messages" && method === "POST") {
        const parsed = JSON.parse(String(init?.body)) as {
          structured_payload?: Record<string, unknown>;
        };
        if (parsed.structured_payload && "permissions" in parsed.structured_payload) {
          return new Response(
            JSON.stringify({
              detail: "Clé interdite dans le payload structuré : 'permissions'.",
            }),
            { status: 400, headers: jsonHeaders },
          );
        }
        return new Response(JSON.stringify(message), { status: 201, headers: jsonHeaders });
      }
      if (url === "/api/messages/msg-1/read" && method === "POST") {
        return new Response(
          JSON.stringify({ message: { ...message, status: "READ" }, marked_read: true }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/collaborations" && method === "GET") {
        return new Response(
          JSON.stringify({ items: [collaboration], total: 1, page: 1, page_size: 25 }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/collaborations" && method === "POST") {
        return new Response(JSON.stringify(collaboration), { status: 201, headers: jsonHeaders });
      }
      if (url === "/api/collaborations/collab-1/respond" && method === "POST") {
        return new Response(
          JSON.stringify({
            ...collaboration,
            status: "ACCEPTED",
            approval_status: "APPROVED",
            response_message_id: "msg-resp",
          }),
          { status: 200, headers: jsonHeaders },
        );
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<CollaborationView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/Merci de préparer le cadrage API/i)).toBeInTheDocument();
    expect(
      (await screen.findAllByText(/Préparer le cadrage conjoint de la mission/i)).length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Gouvernance: gov-collab-1/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Envoyer \(informationnel\)/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/messages",
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByRole("status")).toHaveTextContent(/Message informationnel enregistré/i);

    fireEvent.change(screen.getByLabelText("Payload structuré JSON"), {
      target: { value: '{"permissions":["governance:approve"]}' },
    });
    fireEvent.click(screen.getByRole("button", { name: /Envoyer \(informationnel\)/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Clé interdite/i);

    fireEvent.click(screen.getByRole("button", { name: /Marquer comme lu/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/messages/msg-1/read",
        expect.objectContaining({ method: "POST" }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Demander la collaboration/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/collaborations",
        expect.objectContaining({ method: "POST" }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Accepter/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/collaborations/collab-1/respond",
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByRole("status")).toHaveTextContent(/Collaboration ACCEPTED/i);
  });

  it("lists governance requests, records CEO decisions and governs missions", async () => {
    const governanceItem = {
      id: "gov-1",
      organization_id: "org-1",
      mission_id: "mis-1",
      mission_title: "Mission Gouvernance",
      collaboration_request_id: "collab-1",
      request_type: "COLLABORATION_APPROVAL",
      status: "PENDING",
      requested_by_user_id: "user-ceo",
      requested_by_agent_id: null,
      decided_by_user_id: null,
      payload: { scope: "Validation croisée" },
      reason: "Validation croisée requise avant acceptation.",
      decision_reason: "",
      idempotency_key: null,
      decided_at: null,
      created_at: "2026-12-19T10:00:00Z",
      updated_at: "2026-12-19T10:00:00Z",
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.startsWith("/api/governance/requests") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: [governanceItem],
            total: 1,
            page: 1,
            page_size: 25,
            counts_by_status: { PENDING: 1, APPROVED: 0, REJECTED: 0 },
          }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/missions") {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "mis-1",
                title: "Mission Gouvernance",
                status: "planned",
                assigned_agent_slug: "awa",
              },
            ],
            total: 1,
            counts_by_status: { planned: 1 },
          }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/governance/requests/gov-1/decision" && method === "POST") {
        return new Response(
          JSON.stringify({
            request: {
              ...governanceItem,
              status: "APPROVED",
              decided_by_user_id: "user-ceo",
              decision_reason: "Validation CEO.",
            },
            collaboration_status: "PENDING",
          }),
          { status: 200, headers: jsonHeaders },
        );
      }
      if (url === "/api/governance/missions/mis-1/cancel" && method === "POST") {
        return new Response(
          JSON.stringify({
            mission_id: "mis-1",
            previous_status: "planned",
            new_status: "cancelled",
            governance_request: null,
          }),
          { status: 200, headers: jsonHeaders },
        );
      }
      return new Response("{}", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<GovernanceView userEmail="ceo@nexora.dev" />);

    expect(await screen.findByText(/Décisions et audit de gouvernance/i)).toBeInTheDocument();
    expect(await screen.findByText(/Validation croisée requise avant acceptation/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /COLLABORATION_APPROVAL/i }));
    expect(
      await screen.findByText(/Approbation CEO requise avant toute acceptation/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Approuver \(CEO\)/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/governance/requests/gov-1/decision",
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByRole("status")).toHaveTextContent(/Demande approuvée par le CEO/i);

    fireEvent.click(screen.getByRole("button", { name: /Annuler définitivement/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/governance/missions/mis-1/cancel",
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByRole("status")).toHaveTextContent(/planned → cancelled/i);
  });
});
