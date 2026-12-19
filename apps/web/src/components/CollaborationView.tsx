"use client";

import {
  CheckCircle2,
  MessageSquare,
  Network,
  RefreshCw,
  Send,
  XCircle,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  AgentMessageItem,
  CollaborationListResponse,
  CollaborationRequestItem,
  ConversationListResponse,
  EventEnvelope,
  MessageListResponse,
  MessageReadResponse,
  MessageType,
  MissionListResponse,
} from "@/lib/types";

interface CollaborationViewProps {
  userEmail: string;
}

const MESSAGE_TYPES: MessageType[] = [
  "INFORMATION_REQUEST",
  "INFORMATION_RESPONSE",
  "COLLABORATION_REQUEST",
  "COLLABORATION_RESPONSE",
  "TASK_NOTIFICATION",
  "DEPENDENCY_NOTIFICATION",
  "DELIVERABLE_HANDOFF",
  "BLOCKER_REPORT",
  "PROGRESS_REPORT",
  "APPROVAL_REQUEST",
  "APPROVAL_RESPONSE",
  "SYSTEM_NOTIFICATION",
];

const STATUS_BADGE: Record<string, string> = {
  PENDING: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  ACCEPTED: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  APPROVED: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  REJECTED: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  CANCELLED: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
  EXPIRED: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
  SENT: "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan",
  READ: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
  NOT_REQUIRED: "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald",
};

export function CollaborationView({ userEmail }: CollaborationViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;

  const [messages, setMessages] = useState<MessageListResponse | null>(null);
  const [conversations, setConversations] = useState<ConversationListResponse | null>(null);
  const [collaborations, setCollaborations] = useState<CollaborationListResponse | null>(null);
  const [missions, setMissions] = useState<MissionListResponse | null>(null);

  const [missionId, setMissionId] = useState("");
  const [senderSlug, setSenderSlug] = useState("awa");
  const [recipientSlug, setRecipientSlug] = useState("moussa");
  const [messageType, setMessageType] = useState<MessageType>("INFORMATION_REQUEST");
  const [content, setContent] = useState(
    "Merci de préparer la coordination technique (information uniquement, sans exécution).",
  );
  const [structuredPayload, setStructuredPayload] = useState('{"priority":"normal"}');

  const [collabMissionId, setCollabMissionId] = useState("");
  const [collabRequester, setCollabRequester] = useState("awa");
  const [collabTarget, setCollabTarget] = useState("moussa");
  const [collabScope, setCollabScope] = useState(
    "Préparer le cadrage conjoint de la mission (information seulement).",
  );
  const [collabReason, setCollabReason] = useState("Réponse CEO depuis la collaboration.");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handleAuthError = useCallback((err: unknown, fallback: string) => {
    if (err instanceof ApiError && err.status === 401) {
      routerRef.current.push("/login");
      routerRef.current.refresh();
      return;
    }
    setError(err instanceof ApiError ? err.message : fallback);
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [msgRes, convRes, collabRes, missionRes] = await Promise.all([
        apiRequest<MessageListResponse>("/api/messages"),
        apiRequest<ConversationListResponse>("/api/messages/conversations"),
        apiRequest<CollaborationListResponse>("/api/collaborations"),
        apiRequest<MissionListResponse>("/api/missions"),
      ]);
      setMessages(msgRes);
      setConversations(convRes);
      setCollaborations(collabRes);
      setMissions(missionRes);
      setMissionId((current) => current || missionRes.items[0]?.id || "");
      setCollabMissionId((current) => current || missionRes.items[0]?.id || "");
    } catch (err) {
      handleAuthError(err, "Impossible de charger la collaboration.");
    } finally {
      setLoading(false);
    }
  }, [handleAuthError]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type === "agent.message.created" ||
        event.type.startsWith("collaboration.") ||
        event.type.startsWith("governance.") ||
        event.type === "mission.created"
      ) {
        void loadAll();
      }
    },
    [loadAll],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function handleSendMessage(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!missionId || content.trim().length < 1) {
      setError("Mission et contenu requis.");
      return;
    }
    let payload: Record<string, unknown> = {};
    if (structuredPayload.trim()) {
      try {
        const parsed: unknown = JSON.parse(structuredPayload);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          payload = parsed as Record<string, unknown>;
        } else {
          setError("Le payload structuré doit être un objet JSON.");
          return;
        }
      } catch {
        setError("JSON invalide dans le payload structuré.");
        return;
      }
    }
    setBusy(true);
    try {
      const created = await apiRequest<AgentMessageItem>("/api/messages", {
        method: "POST",
        body: {
          mission_id: missionId,
          sender_agent_slug: senderSlug || null,
          recipient_agent_slug: recipientSlug || null,
          message_type: messageType,
          content: content.trim(),
          structured_payload: payload,
        },
      });
      setNotice(
        `Message informationnel enregistré (${created.message_type}, fil ${created.thread_key}).`,
      );
      await loadAll();
    } catch (err) {
      handleAuthError(err, "Envoi du message impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleMarkRead(messageId: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<MessageReadResponse>(`/api/messages/${messageId}/read`, {
        method: "POST",
      });
      setNotice(
        res.marked_read
          ? "Message marqué comme lu."
          : "Message déjà marqué comme lu (idempotent).",
      );
      await loadAll();
    } catch (err) {
      handleAuthError(err, "Marquage du message impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateCollaboration(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!collabMissionId || collabScope.trim().length < 3) {
      setError("Mission et périmètre requis.");
      return;
    }
    setBusy(true);
    try {
      const created = await apiRequest<CollaborationRequestItem>("/api/collaborations", {
        method: "POST",
        body: {
          mission_id: collabMissionId,
          requester_agent_slug: collabRequester,
          target_agent_slug: collabTarget,
          scope: collabScope.trim(),
        },
      });
      setNotice(
        `Demande de collaboration créée (${created.status}, approbation ${created.approval_status}).`,
      );
      await loadAll();
    } catch (err) {
      handleAuthError(err, "Création de la collaboration impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRespond(collaborationId: string, decision: "accept" | "reject") {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<CollaborationRequestItem>(
        `/api/collaborations/${collaborationId}/respond`,
        {
          method: "POST",
          body: {
            decision,
            reason: collabReason.trim() || "Décision de collaboration.",
          },
        },
      );
      setNotice(
        `Collaboration ${updated.status} (approbation ${updated.approval_status}).`,
      );
      await loadAll();
    } catch (err) {
      handleAuthError(err, "Réponse à la collaboration impossible.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Phase 5 · Communication inter-agents
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Network className="h-5 w-5 text-nexora-cyan" />
              Collaboration gouvernée
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Messages structurés informationnels uniquement. Toute demande sensible crée une
              demande de gouvernance soumise au CEO ; aucun agent n&apos;est lancé.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading || busy}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted hover:text-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Actualiser
          </button>
        </div>

        {error ? (
          <div
            role="alert"
            className="rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-4 py-3 text-sm text-nexora-pink"
          >
            {error}
          </div>
        ) : null}
        {notice ? (
          <div
            role="status"
            className="rounded-xl border border-nexora-emerald/40 bg-nexora-emerald/10 px-4 py-3 text-sm text-nexora-emerald"
          >
            {notice}
          </div>
        ) : null}

        <section className="grid gap-6 lg:grid-cols-[1.1fr_1fr]">
          <div className="nexora-panel space-y-3 rounded-2xl p-4">
            <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
              <MessageSquare className="h-3.5 w-3.5 text-nexora-cyan" />
              Messages inter-agents ({messages?.total ?? 0} · {messages?.unread_count ?? 0} non lus)
            </h2>

            <form
              onSubmit={handleSendMessage}
              className="grid gap-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3"
            >
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Mission du message"
                  value={missionId}
                  onChange={(e) => setMissionId(e.target.value)}
                  className="min-w-[180px] flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="">Sélectionner une mission</option>
                  {(missions?.items ?? []).map((mission) => (
                    <option key={mission.id} value={mission.id}>
                      {mission.title}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Type de message"
                  value={messageType}
                  onChange={(e) => setMessageType(e.target.value as MessageType)}
                  className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                >
                  {MESSAGE_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {type}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Agent émetteur"
                  value={senderSlug}
                  onChange={(e) => setSenderSlug(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="">Utilisateur courant</option>
                  {["awa", "moussa", "fatou", "aminata", "cheikh"].map((slug) => (
                    <option key={slug} value={slug}>
                      {slug}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Agent destinataire"
                  value={recipientSlug}
                  onChange={(e) => setRecipientSlug(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                >
                  <option value="">Aucun</option>
                  {["awa", "moussa", "fatou", "aminata", "cheikh"].map((slug) => (
                    <option key={slug} value={slug}>
                      {slug}
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                aria-label="Contenu du message"
                value={content}
                onChange={(e) => setContent(e.target.value)}
                rows={2}
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
              />
              <input
                aria-label="Payload structuré JSON"
                value={structuredPayload}
                onChange={(e) => setStructuredPayload(e.target.value)}
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 font-mono text-[11px] text-white"
              />
              <button
                type="submit"
                disabled={busy || !missionId}
                className="justify-self-start inline-flex items-center gap-1.5 rounded-lg border border-nexora-violet bg-nexora-violet/20 px-3 py-1.5 font-mono text-xs text-white hover:bg-nexora-violet/35 disabled:opacity-50"
              >
                <Send className="h-3 w-3" />
                Envoyer (informationnel)
              </button>
            </form>

            {loading && !messages ? (
              <p className="py-8 text-center text-sm text-nexora-muted">Chargement...</p>
            ) : !messages || messages.items.length === 0 ? (
              <p className="py-8 text-center text-sm text-nexora-muted">
                Aucun message inter-agent enregistré.
              </p>
            ) : (
              <div className="max-h-[440px] space-y-2 overflow-y-auto pr-1">
                {messages.items.map((msg) => (
                  <div
                    key={msg.id}
                    className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-nexora-cyan">
                        {msg.sender_agent_slug ?? "Utilisateur"} →{" "}
                        {msg.recipient_agent_slug ?? "Organisation"}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          STATUS_BADGE[msg.status] ?? STATUS_BADGE.SENT
                        }`}
                      >
                        {msg.status}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                      {msg.message_type} · {msg.thread_key}
                    </p>
                    <p className="mt-1 text-nexora-text">{msg.content}</p>
                    {Object.keys(msg.structured_payload).length > 0 ? (
                      <pre className="mt-1 overflow-x-auto rounded-lg bg-nexora-bg p-2 font-mono text-[10px] text-nexora-muted">
                        {JSON.stringify(msg.structured_payload)}
                      </pre>
                    ) : null}
                    {msg.status === "SENT" ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleMarkRead(msg.id)}
                        className="mt-2 rounded-lg border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-muted hover:text-white disabled:opacity-50"
                      >
                        Marquer comme lu
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>
            )}

            <div className="border-t border-nexora-border pt-3">
              <p className="font-mono text-[11px] uppercase text-nexora-muted">
                Fils de conversation ({conversations?.total ?? 0})
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                {(conversations?.items ?? []).map((conv) => (
                  <span
                    key={conv.thread_key}
                    className="rounded-full border border-nexora-border bg-nexora-bg/60 px-2.5 py-1 font-mono text-[10px] text-nexora-muted"
                  >
                    {conv.thread_key} · {conv.message_count} msg · {conv.unread_count} non lu(s)
                  </span>
                ))}
              </div>
            </div>
          </div>

          <div className="nexora-panel space-y-3 rounded-2xl p-4">
            <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
              Demandes de collaboration ({collaborations?.total ?? 0})
            </h2>

            <form
              onSubmit={handleCreateCollaboration}
              className="grid gap-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3"
            >
              <select
                aria-label="Mission de collaboration"
                value={collabMissionId}
                onChange={(e) => setCollabMissionId(e.target.value)}
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
              >
                <option value="">Sélectionner une mission</option>
                {(missions?.items ?? []).map((mission) => (
                  <option key={mission.id} value={mission.id}>
                    {mission.title}
                  </option>
                ))}
              </select>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Agent demandeur"
                  value={collabRequester}
                  onChange={(e) => setCollabRequester(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                >
                  {["awa", "moussa", "fatou", "aminata", "cheikh"].map((slug) => (
                    <option key={slug} value={slug}>
                      {slug}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Agent cible"
                  value={collabTarget}
                  onChange={(e) => setCollabTarget(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
                >
                  {["awa", "moussa", "fatou", "aminata", "cheikh"].map((slug) => (
                    <option key={slug} value={slug}>
                      {slug}
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                aria-label="Périmètre de la collaboration"
                value={collabScope}
                onChange={(e) => setCollabScope(e.target.value)}
                rows={2}
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
              />
              <button
                type="submit"
                disabled={busy || !collabMissionId}
                className="justify-self-start rounded-lg border border-nexora-cyan/60 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/20 disabled:opacity-50"
              >
                Demander la collaboration
              </button>
            </form>

            <input
              aria-label="Raison de la réponse de collaboration"
              value={collabReason}
              onChange={(e) => setCollabReason(e.target.value)}
              className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white"
            />

            {!collaborations || collaborations.items.length === 0 ? (
              <p className="py-6 text-center text-xs text-nexora-muted">
                Aucune demande de collaboration.
              </p>
            ) : (
              <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
                {collaborations.items.map((item) => (
                  <div
                    key={item.id}
                    className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-white">
                        {item.requester_agent_slug} → {item.target_agent_slug}
                      </span>
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                            STATUS_BADGE[item.status] ?? STATUS_BADGE.PENDING
                          }`}
                        >
                          {item.status}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                            STATUS_BADGE[item.approval_status] ?? STATUS_BADGE.PENDING
                          }`}
                        >
                          CEO: {item.approval_status}
                        </span>
                      </div>
                    </div>
                    <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                      {item.mission_title}
                    </p>
                    <p className="mt-1 text-nexora-text">{item.scope}</p>
                    {item.governance_request_id ? (
                      <p className="mt-1 font-mono text-[10px] text-nexora-amber">
                        Gouvernance: {item.governance_request_id}
                      </p>
                    ) : null}
                    {item.status === "PENDING" ? (
                      <div className="mt-2 flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRespond(item.id, "accept")}
                          className="inline-flex items-center gap-1 rounded-lg border border-nexora-emerald/50 px-2 py-0.5 font-mono text-[10px] text-nexora-emerald hover:bg-nexora-emerald/10 disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3 w-3" />
                          Accepter
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRespond(item.id, "reject")}
                          className="inline-flex items-center gap-1 rounded-lg border border-nexora-pink/50 px-2 py-0.5 font-mono text-[10px] text-nexora-pink hover:bg-nexora-pink/10 disabled:opacity-50"
                        >
                          <XCircle className="h-3 w-3" />
                          Refuser
                        </button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
