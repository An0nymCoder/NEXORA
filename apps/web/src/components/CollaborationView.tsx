"use client";

import {
  CheckCircle2,
  Lock,
  MessageSquare,
  Network,
  RefreshCw,
  Send,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  AgentMessageItem,
  AgentSummary,
  CollaborationListResponse,
  CollaborationRequestItem,
  ConversationListResponse,
  EventEnvelope,
  MessageListResponse,
  MessageReadResponse,
  MessageThreadSummary,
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

const MESSAGE_TYPE_LABELS: Record<MessageType, string> = {
  INFORMATION_REQUEST: "Demande d'information",
  INFORMATION_RESPONSE: "Réponse d'information",
  COLLABORATION_REQUEST: "Demande de collaboration",
  COLLABORATION_RESPONSE: "Réponse de collaboration",
  TASK_NOTIFICATION: "Notification de tâche",
  DEPENDENCY_NOTIFICATION: "Notification de dépendance",
  DELIVERABLE_HANDOFF: "Transmission de livrable",
  BLOCKER_REPORT: "Signalement de blocage",
  PROGRESS_REPORT: "Point d'avancement",
  APPROVAL_REQUEST: "Demande d'approbation",
  APPROVAL_RESPONSE: "Réponse d'approbation",
  SYSTEM_NOTIFICATION: "Notification système",
};

const STATUS_BADGE: Record<string, string> = {
  PENDING: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  ACCEPTED: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  APPROVED: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  COMPLETED: "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan",
  REJECTED: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  CANCELLED: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
  EXPIRED: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
  SENT: "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan",
  READ: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
  NOT_REQUIRED: "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald",
};

const STATUS_LABEL: Record<string, string> = {
  PENDING: "En attente",
  ACCEPTED: "Acceptée",
  APPROVED: "Approuvée",
  COMPLETED: "Clôturée",
  REJECTED: "Refusée",
  CANCELLED: "Annulée",
  EXPIRED: "Expirée",
  SENT: "Envoyé",
  READ: "Lu",
  NOT_REQUIRED: "Non requise",
};

export function CollaborationView({ userEmail }: CollaborationViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [messages, setMessages] = useState<MessageListResponse | null>(null);
  const [conversations, setConversations] = useState<ConversationListResponse | null>(null);
  const [collaborations, setCollaborations] = useState<CollaborationListResponse | null>(null);
  const [missions, setMissions] = useState<MissionListResponse | null>(null);
  const [agents, setAgents] = useState<AgentSummary[]>([]);

  const [activeThreadKey, setActiveThreadKey] = useState<string | null>(null);

  const [missionId, setMissionId] = useState("");
  const [senderSlug, setSenderSlug] = useState("");
  const [recipientSlug, setRecipientSlug] = useState("");
  const [messageType, setMessageType] = useState<MessageType>("INFORMATION_REQUEST");
  const [content, setContent] = useState("");
  const [msgPriority, setMsgPriority] = useState<"low" | "normal" | "high" | "urgent">("normal");
  const [msgSubject, setMsgSubject] = useState("");
  const [msgNote, setMsgNote] = useState("");

  const [collabMissionId, setCollabMissionId] = useState("");
  const [collabRequester, setCollabRequester] = useState("");
  const [collabTarget, setCollabTarget] = useState("");
  const [collabScope, setCollabScope] = useState("");
  const [cardReasons, setCardReasons] = useState<Record<string, string>>({});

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

  const loadAll = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const [msgRes, convRes, collabRes, missionRes, agentRes] = await Promise.all([
          apiRequest<MessageListResponse>("/api/messages"),
          apiRequest<ConversationListResponse>("/api/messages/conversations"),
          apiRequest<CollaborationListResponse>("/api/collaborations"),
          apiRequest<MissionListResponse>("/api/missions"),
          apiRequest<AgentSummary[]>("/api/agents"),
        ]);
        setMessages(msgRes);
        setConversations(convRes);
        setCollaborations(collabRes);
        setMissions(missionRes);
        setAgents(agentRes);

        const defaultLeads = agentRes.filter((a) => a.is_lead);
        const firstSlug = defaultLeads[0]?.slug ?? agentRes[0]?.slug ?? "";
        const secondSlug = defaultLeads[1]?.slug ?? agentRes[1]?.slug ?? firstSlug;

        setMissionId((current) => current || missionRes.items[0]?.id || "");
        setCollabMissionId((current) => current || missionRes.items[0]?.id || "");
        setSenderSlug((current) => current || firstSlug);
        setRecipientSlug((current) => current || secondSlug);
        setCollabRequester((current) => current || firstSlug);
        setCollabTarget((current) => current || secondSlug);
      } catch (err) {
        handleAuthError(err, "Impossible de charger la collaboration.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [handleAuthError],
  );

  useEffect(() => {
    void loadAll(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadAll]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type === "agent.message.created" ||
        event.type.startsWith("collaboration.") ||
        event.type.startsWith("governance.") ||
        event.type === "mission.created"
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadAll(true);
        }, 300);
      }
    },
    [loadAll],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  const leadOrAllAgents = useMemo(() => {
    const leads = agents.filter((a) => a.is_lead);
    return leads.length > 0 ? leads : agents;
  }, [agents]);

  const visibleMessages = useMemo(() => {
    const items = messages?.items ?? [];
    if (!activeThreadKey) return items;
    return items.filter((m) => m.thread_key === activeThreadKey);
  }, [messages?.items, activeThreadKey]);

  async function handleSendMessage(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!missionId || content.trim().length < 2) {
      setError("Sélectionnez une mission et saisissez un message.");
      return;
    }

    const structured_payload: Record<string, unknown> = {
      priority: msgPriority,
    };
    if (msgSubject.trim()) structured_payload.subject = msgSubject.trim();
    if (msgNote.trim()) structured_payload.note = msgNote.trim();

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
          structured_payload,
        },
      });
      setContent("");
      setMsgSubject("");
      setMsgNote("");
      setNotice(
        `Message enregistré (${MESSAGE_TYPE_LABELS[created.message_type] ?? created.message_type}).`,
      );
      await loadAll(true);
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
      setNotice(res.marked_read ? "Message marqué comme lu." : "Message déjà lu.");
      await loadAll(true);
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
      setError("Mission et périmètre requis (3 caractères min.).");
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
      setCollabScope("");
      setNotice(
        `Demande créée (${STATUS_LABEL[created.status] ?? created.status}, validation CEO : ${STATUS_LABEL[created.approval_status] ?? created.approval_status}).`,
      );
      await loadAll(true);
    } catch (err) {
      handleAuthError(err, "Création de la collaboration impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRespond(collaborationId: string, decision: "accept" | "reject") {
    const reason = (cardReasons[collaborationId] ?? "").trim();
    if (decision === "reject" && reason.length < 3) {
      setError("Veuillez saisir un motif de refus (3 caractères min.) sur la demande concernée.");
      return;
    }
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
            reason: reason || "Collaboration acceptée par le CEO.",
          },
        },
      );
      setCardReasons((prev) => ({ ...prev, [collaborationId]: "" }));
      setNotice(
        `Collaboration ${STATUS_LABEL[updated.status] ?? updated.status} (approbation : ${STATUS_LABEL[updated.approval_status] ?? updated.approval_status}).`,
      );
      await loadAll(true);
    } catch (err) {
      handleAuthError(err, "Réponse à la collaboration impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCloseCollaboration(
    collaborationId: string,
    outcome: "completed" | "cancelled",
  ) {
    const reason = (cardReasons[collaborationId] ?? "").trim();
    if (outcome === "cancelled" && reason.length < 3) {
      setError("Veuillez saisir un motif d'annulation (3 caractères min.) sur la demande concernée.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<CollaborationRequestItem>(
        `/api/collaborations/${collaborationId}/close`,
        {
          method: "POST",
          body: {
            outcome,
            reason: reason || "Collaboration clôturée par le CEO.",
          },
        },
      );
      setCardReasons((prev) => ({ ...prev, [collaborationId]: "" }));
      setNotice(
        `Collaboration clôturée (${STATUS_LABEL[updated.status] ?? updated.status}).`,
      );
      await loadAll(true);
    } catch (err) {
      handleAuthError(err, "Clôture de la collaboration impossible.");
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
              Coordination inter-équipes
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Network className="h-5 w-5 text-nexora-cyan" />
              Collaboration gouvernée
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Messages structurés d&apos;information et demandes de coopération encadrées par validation CEO.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadAll(false)}
            disabled={loading || busy}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted hover:text-white disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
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
          {/* Messages */}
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
                  className="min-w-[180px] flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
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
                  className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  {MESSAGE_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {MESSAGE_TYPE_LABELS[type]}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Agent émetteur"
                  value={senderSlug}
                  onChange={(e) => setSenderSlug(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <option value="">Direction (CEO)</option>
                  {leadOrAllAgents.map((ag) => (
                    <option key={ag.id} value={ag.slug}>
                      {ag.display_name} ({ag.department_name})
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Agent destinataire"
                  value={recipientSlug}
                  onChange={(e) => setRecipientSlug(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <option value="">Toute l&apos;organisation</option>
                  {leadOrAllAgents.map((ag) => (
                    <option key={ag.id} value={ag.slug}>
                      {ag.display_name} ({ag.department_name})
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                aria-label="Contenu du message"
                value={content}
                onChange={(e) => setContent(e.target.value)}
                rows={2}
                placeholder="Rédigez votre message de coordination..."
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              />
              <div className="grid gap-2 sm:grid-cols-3">
                <select
                  aria-label="Priorité du message"
                  value={msgPriority}
                  onChange={(e) =>
                    setMsgPriority(e.target.value as "low" | "normal" | "high" | "urgent")
                  }
                  className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <option value="low">Priorité basse</option>
                  <option value="normal">Priorité normale</option>
                  <option value="high">Priorité haute</option>
                  <option value="urgent">Urgente</option>
                </select>
                <input
                  aria-label="Objet ou référence"
                  value={msgSubject}
                  onChange={(e) => setMsgSubject(e.target.value)}
                  placeholder="Objet / réf. (optionnel)"
                  className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
                <input
                  aria-label="Note complémentaire"
                  value={msgNote}
                  onChange={(e) => setMsgNote(e.target.value)}
                  placeholder="Note (optionnelle)"
                  className="rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>
              <button
                type="submit"
                disabled={busy || !missionId}
                className="justify-self-start inline-flex items-center gap-1.5 rounded-lg border border-nexora-violet bg-nexora-violet/20 px-3 py-1.5 font-mono text-xs text-white hover:bg-nexora-violet/35 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <Send className="h-3 w-3" />
                Envoyer le message
              </button>
            </form>

            {/* Fils de conversation cliquables */}
            <div className="border-t border-nexora-border pt-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-mono text-[11px] uppercase text-nexora-muted">
                  Fils de conversation ({conversations?.total ?? 0})
                </p>
                {activeThreadKey ? (
                  <button
                    type="button"
                    onClick={() => setActiveThreadKey(null)}
                    className="font-mono text-[10px] text-nexora-cyan hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    Afficher tous les fils
                  </button>
                ) : null}
              </div>
              <div className="mt-2 flex flex-wrap gap-2">
                {(conversations?.items ?? []).map((conv: MessageThreadSummary) => {
                  const selected = activeThreadKey === conv.thread_key;
                  return (
                    <button
                      key={conv.thread_key}
                      type="button"
                      onClick={() =>
                        setActiveThreadKey(selected ? null : conv.thread_key)
                      }
                      className={`rounded-full border px-2.5 py-1 font-mono text-[10px] transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                        selected
                          ? "border-nexora-cyan bg-nexora-cyan/15 text-nexora-cyan"
                          : "border-nexora-border bg-nexora-bg/60 text-nexora-muted hover:text-white"
                      }`}
                    >
                      {conv.thread_key} · {conv.message_count} msg · {conv.unread_count} non lu(s)
                    </button>
                  );
                })}
              </div>
            </div>

            {loading && !messages ? (
              <p className="py-8 text-center text-sm text-nexora-muted">Chargement...</p>
            ) : visibleMessages.length === 0 ? (
              <p className="py-8 text-center text-sm text-nexora-muted">
                Aucun message pour ce filtre.
              </p>
            ) : (
              <div className="max-h-[440px] space-y-2 overflow-y-auto pr-1">
                {visibleMessages.map((msg) => (
                  <div
                    key={msg.id}
                    className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-[11px] text-nexora-cyan">
                        {msg.sender_agent_slug ?? "Direction"} →{" "}
                        {msg.recipient_agent_slug ?? "Organisation"}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          STATUS_BADGE[msg.status] ?? STATUS_BADGE.SENT
                        }`}
                      >
                        {STATUS_LABEL[msg.status] ?? msg.status}
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                      {MESSAGE_TYPE_LABELS[msg.message_type] ?? msg.message_type} · {msg.thread_key}
                    </p>
                    <p className="mt-1 text-nexora-text">{msg.content}</p>
                    {Object.keys(msg.structured_payload).length > 0 ? (
                      <div className="mt-1.5 flex flex-wrap gap-1.5 font-mono text-[10px]">
                        {Object.entries(msg.structured_payload).map(([k, v]) => (
                          <span
                            key={k}
                            className="rounded border border-nexora-border bg-nexora-bg px-2 py-0.5 text-nexora-muted"
                          >
                            {k} : {String(v)}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {msg.status === "SENT" ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleMarkRead(msg.id)}
                        className="mt-2 rounded-lg border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-muted hover:text-white disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        Marquer comme lu
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Demandes de collaboration */}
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
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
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
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  {leadOrAllAgents.map((ag) => (
                    <option key={ag.id} value={ag.slug}>
                      {ag.display_name} ({ag.department_name})
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Agent cible"
                  value={collabTarget}
                  onChange={(e) => setCollabTarget(e.target.value)}
                  className="flex-1 rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  {leadOrAllAgents.map((ag) => (
                    <option key={ag.id} value={ag.slug}>
                      {ag.display_name} ({ag.department_name})
                    </option>
                  ))}
                </select>
              </div>
              <textarea
                aria-label="Périmètre de la collaboration"
                value={collabScope}
                onChange={(e) => setCollabScope(e.target.value)}
                rows={2}
                placeholder="Décrivez le périmètre et l'objectif de cette collaboration..."
                className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              />
              <button
                type="submit"
                disabled={busy || !collabMissionId}
                className="justify-self-start rounded-lg border border-nexora-cyan/60 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Demander la collaboration
              </button>
            </form>

            {loading && !collaborations ? (
              <p className="py-8 text-center text-sm text-nexora-muted">
                Chargement des collaborations...
              </p>
            ) : !collaborations || collaborations.items.length === 0 ? (
              <p className="py-6 text-center text-xs text-nexora-muted">
                Aucune demande de collaboration.
              </p>
            ) : (
              <div className="max-h-[480px] space-y-2.5 overflow-y-auto pr-1">
                {collaborations.items.map((item) => {
                  const reasonVal = cardReasons[item.id] ?? "";
                  const canDecide = item.status === "PENDING";
                  const canClose = item.status === "ACCEPTED";
                  return (
                    <div
                      key={item.id}
                      className="space-y-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-white">
                          {item.requester_agent_name || item.requester_agent_slug} →{" "}
                          {item.target_agent_name || item.target_agent_slug}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                              STATUS_BADGE[item.status] ?? STATUS_BADGE.PENDING
                            }`}
                          >
                            {STATUS_LABEL[item.status] ?? item.status}
                          </span>
                          <span
                            className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                              STATUS_BADGE[item.approval_status] ?? STATUS_BADGE.PENDING
                            }`}
                          >
                            CEO : {STATUS_LABEL[item.approval_status] ?? item.approval_status}
                          </span>
                        </div>
                      </div>
                      <p className="font-mono text-[10px] text-nexora-muted">{item.mission_title}</p>
                      <p className="text-nexora-text">{item.scope}</p>
                      {item.governance_request_id ? (
                        <p className="font-mono text-[10px] text-nexora-amber">
                          Décision liée :{" "}
                          <Link
                            href="/governance"
                            className="underline hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          >
                            Gouvernance #{item.governance_request_id.slice(0, 8)} →
                          </Link>
                        </p>
                      ) : null}

                      {(canDecide || canClose) ? (
                        <div className="space-y-2 border-t border-nexora-border/60 pt-2">
                          <input
                            aria-label={`Motif pour la collaboration ${item.id.slice(0, 8)}`}
                            value={reasonVal}
                            onChange={(e) =>
                              setCardReasons((prev) => ({
                                ...prev,
                                [item.id]: e.target.value,
                              }))
                            }
                            placeholder={
                              canDecide
                                ? "Motif (obligatoire en cas de refus)..."
                                : "Note de clôture (obligatoire pour annuler)..."
                            }
                            className="w-full rounded-lg border border-nexora-border bg-nexora-bg px-2.5 py-1 text-[11px] text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          />
                          <div className="flex flex-wrap gap-2">
                            {canDecide ? (
                              <>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void handleRespond(item.id, "accept")}
                                  className="inline-flex items-center gap-1 rounded-lg border border-nexora-emerald/50 px-2.5 py-1 font-mono text-[10px] text-nexora-emerald hover:bg-nexora-emerald/10 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                                >
                                  <CheckCircle2 className="h-3 w-3" />
                                  Accepter
                                </button>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void handleRespond(item.id, "reject")}
                                  className="inline-flex items-center gap-1 rounded-lg border border-nexora-pink/50 px-2.5 py-1 font-mono text-[10px] text-nexora-pink hover:bg-nexora-pink/10 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                                >
                                  <XCircle className="h-3 w-3" />
                                  Refuser
                                </button>
                              </>
                            ) : null}
                            {canClose ? (
                              <>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() =>
                                    void handleCloseCollaboration(item.id, "completed")
                                  }
                                  className="inline-flex items-center gap-1 rounded-lg border border-nexora-cyan/50 bg-nexora-cyan/10 px-2.5 py-1 font-mono text-[10px] text-nexora-cyan hover:bg-nexora-cyan/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                                >
                                  <Lock className="h-3 w-3" />
                                  Clôturer
                                </button>
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() =>
                                    void handleCloseCollaboration(item.id, "cancelled")
                                  }
                                  className="inline-flex items-center gap-1 rounded-lg border border-nexora-pink/50 px-2.5 py-1 font-mono text-[10px] text-nexora-pink hover:bg-nexora-pink/10 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                                >
                                  <XCircle className="h-3 w-3" />
                                  Annuler
                                </button>
                              </>
                            ) : null}
                          </div>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
