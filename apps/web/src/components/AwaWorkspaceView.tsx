"use client";

import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  MessageSquarePlus,
  Send,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  ConversationDetailResponse,
  ConversationReportResponse,
  ConversationSummary,
  EventEnvelope,
  MissionSummary,
} from "@/lib/types";

interface AwaWorkspaceViewProps {
  userEmail: string;
}

const PLANNER_MODE_LABELS: Record<string, string> = {
  controlled_simulation: "Planification assistée",
  structured_planner: "Planificateur structuré",
  ai_gateway: "Assistant IA connecté",
  antigravity_llm: "Assistant IA connecté",
  antigravity_runtime: "Moteur d'orchestration",
};

const MISSION_STATUS_LABELS: Record<string, string> = {
  draft: "Brouillon",
  planned: "Planifiée",
  awaiting_approval: "Validation CEO",
  queued: "En file",
  running: "En cours",
  blocked: "Bloquée",
  review: "En revue",
  completed: "Terminée",
  failed: "Échouée",
  cancelled: "Annulée",
};

export function AwaWorkspaceView({ userEmail }: AwaWorkspaceViewProps) {
  const router = useRouter();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ConversationDetailResponse | null>(null);
  const [report, setReport] = useState<ConversationReportResponse | null>(null);

  const [newTitle, setNewTitle] = useState("");
  const [newInitialMsg, setNewInitialMsg] = useState("");
  const [messageInput, setMessageInput] = useState("");

  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [sending, setSending] = useState(false);
  const [creating, setCreating] = useState(false);
  const [dispatchingMsgId, setDispatchingMsgId] = useState<string | null>(null);
  const [dispatchingBusy, setDispatchingBusy] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const detailReqSeqRef = useRef(0);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = useCallback(
    async (silent = false) => {
      if (!silent) setLoadingList(true);
      try {
        const list = await apiRequest<ConversationSummary[]>("/api/conversations");
        setConversations(list);
        setSelectedId((prev) => prev ?? (list[0]?.id ?? null));
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        setError(
          err instanceof ApiError
            ? err.message
            : "Impossible de charger les conversations.",
        );
      } finally {
        if (!silent) setLoadingList(false);
      }
    },
    [router],
  );

  const loadDetail = useCallback(
    async (convId: string, silent = false) => {
      const seq = ++detailReqSeqRef.current;
      if (!silent) setLoadingDetail(true);
      try {
        const res = await apiRequest<ConversationDetailResponse>(
          `/api/conversations/${convId}`,
        );
        if (seq !== detailReqSeqRef.current) return;
        setDetail(res);
      } catch (err) {
        if (seq !== detailReqSeqRef.current) return;
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        setError(
          err instanceof ApiError
            ? err.message
            : "Impossible de charger la conversation.",
        );
      } finally {
        if (seq === detailReqSeqRef.current && !silent) {
          setLoadingDetail(false);
        }
      }
    },
    [router],
  );

  useEffect(() => {
    void loadConversations(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadConversations]);

  useEffect(() => {
    if (selectedId) {
      setReport(null);
      void loadDetail(selectedId, false);
    } else {
      detailReqSeqRef.current += 1;
      setDetail(null);
    }
  }, [selectedId, loadDetail]);

  useEffect(() => {
    if (detail?.messages.length && typeof messagesEndRef.current?.scrollIntoView === "function") {
      messagesEndRef.current.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [detail?.messages.length, selectedId]);

  const handleSseEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        event.type === "conversation.message_created" ||
        event.type === "mission.created" ||
        event.type === "mission.status_changed" ||
        event.type === "mission.delegated"
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadConversations(true);
          if (selectedId) {
            void loadDetail(selectedId, true);
          }
        }, 300);
      }
    },
    [loadConversations, loadDetail, selectedId],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleSseEvent,
  });

  async function handleCreateConversation(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (newTitle.trim().length < 2) {
      setError("Veuillez saisir un titre de conversation (2 caractères min.).");
      return;
    }
    setCreating(true);
    try {
      const created = await apiRequest<ConversationDetailResponse>("/api/conversations", {
        method: "POST",
        timeoutMs: 120000,
        body: {
          title: newTitle.trim(),
          initial_message: newInitialMsg.trim() ? newInitialMsg.trim() : null,
        },
      });
      detailReqSeqRef.current += 1;
      setNewTitle("");
      setNewInitialMsg("");
      setSelectedId(created.conversation.id);
      setDetail(created);
      await loadConversations(true);
      setNotice("Conversation créée avec Awa.");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Erreur lors de la création.");
    } finally {
      setCreating(false);
    }
  }

  async function submitMessage() {
    if (!selectedId) return;
    setError(null);
    setNotice(null);
    if (!messageInput.trim()) {
      setError("Veuillez saisir une demande ou réponse pour Awa.");
      return;
    }
    setSending(true);
    try {
      const updated = await apiRequest<ConversationDetailResponse>(
        `/api/conversations/${selectedId}/messages`,
        {
          method: "POST",
          timeoutMs: 120000,
          body: { content: messageInput.trim() },
        },
      );
      detailReqSeqRef.current += 1;
      setMessageInput("");
      setDetail(updated);
      await loadConversations(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Impossible d'envoyer le message.");
    } finally {
      setSending(false);
    }
  }

  async function handleSendMessage(event: FormEvent) {
    event.preventDefault();
    await submitMessage();
  }

  function handleMessageKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!sending) {
        void submitMessage();
      }
    }
  }

  async function confirmDispatchPlan() {
    if (!selectedId || !dispatchingMsgId) return;
    setDispatchingBusy(true);
    setError(null);
    setNotice(null);
    try {
      const createdMissions = await apiRequest<MissionSummary[]>(
        `/api/conversations/${selectedId}/dispatch-plan`,
        {
          method: "POST",
          body: { message_id: dispatchingMsgId },
        },
      );
      setDispatchingMsgId(null);
      setNotice(`${createdMissions.length} mission(s) créée(s) et déléguée(s) aux responsables.`);
      await loadDetail(selectedId, true);
      await loadConversations(true);
    } catch (err) {
      setDispatchingMsgId(null);
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Échec de la délégation.");
    } finally {
      setDispatchingBusy(false);
    }
  }

  async function handleGenerateReport() {
    if (!selectedId) return;
    setError(null);
    try {
      const rep = await apiRequest<ConversationReportResponse>(
        `/api/conversations/${selectedId}/report`,
      );
      setReport(rep);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Impossible de générer le rapport.");
    }
  }

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Secrétariat Général · Mode rapide
            </p>
            <h1 className="mt-1 text-2xl font-semibold text-white">
              Bureau d&apos;Awa — Conversations &amp; Délégation
            </h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/awa/plans"
              className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/50 bg-nexora-cyan/10 px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Planification guidée
            </Link>
            <span className="rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-3 py-1 font-mono text-[11px] text-nexora-emerald">
              Mode rapide · Validation CEO requise
            </span>
          </div>
        </div>

        {error ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {notice ? (
          <div
            role="status"
            className="flex items-center gap-2 rounded-2xl border border-nexora-emerald/50 bg-nexora-emerald/10 p-4 text-sm text-nexora-emerald"
          >
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{notice}</span>
          </div>
        ) : null}

        <div className="grid gap-6 lg:grid-cols-12">
          {/* Colonne gauche */}
          <aside className="space-y-4 lg:col-span-4">
            <form
              onSubmit={handleCreateConversation}
              className="nexora-panel space-y-3 rounded-2xl p-4"
            >
              <div className="flex items-center gap-2 font-mono text-xs uppercase text-nexora-cyan">
                <MessageSquarePlus className="h-4 w-4" />
                Nouvelle conversation
              </div>
              <div>
                <label htmlFor="awa-conv-title" className="sr-only">
                  Titre de la conversation
                </label>
                <input
                  id="awa-conv-title"
                  aria-label="Titre de la conversation"
                  placeholder="Titre (ex : Lancement produit Q1)"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>
              <div>
                <label htmlFor="awa-conv-init" className="sr-only">
                  Demande initiale pour Awa
                </label>
                <textarea
                  id="awa-conv-init"
                  aria-label="Demande initiale pour Awa"
                  rows={3}
                  placeholder="Demande initiale pour Awa (optionnelle)..."
                  value={newInitialMsg}
                  onChange={(e) => setNewInitialMsg(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>
              <button
                type="submit"
                disabled={creating}
                className="w-full rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3 py-2 font-mono text-xs font-medium text-nexora-cyan hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                {creating ? "Création..." : "Démarrer avec Awa"}
              </button>
            </form>

            <div className="nexora-panel space-y-2.5 rounded-2xl p-4">
              <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                Conversations ({conversations.length})
              </h2>
              {loadingList ? (
                <p className="font-mono text-xs text-nexora-muted">Chargement...</p>
              ) : conversations.length === 0 ? (
                <p className="text-xs text-nexora-muted">Aucune conversation enregistrée.</p>
              ) : (
                <div className="space-y-2">
                  {conversations.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => setSelectedId(c.id)}
                      className={`w-full rounded-xl border p-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                        selectedId === c.id
                          ? "border-nexora-cyan bg-nexora-cyan/10"
                          : "border-nexora-border bg-nexora-bg/50 hover:border-white/30"
                      }`}
                    >
                      <p className="truncate text-sm font-medium text-white">{c.title}</p>
                      <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                        {c.message_count} msg · {c.mission_count} mission(s)
                      </p>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </aside>

          {/* Colonne droite */}
          <section className="space-y-4 lg:col-span-8">
            {!selectedId ? (
              <div className="nexora-panel rounded-2xl p-8 text-center text-sm text-nexora-muted">
                Sélectionnez une conversation ou créez-en une nouvelle pour échanger avec Awa.
              </div>
            ) : loadingDetail && !detail ? (
              <div className="nexora-panel rounded-2xl p-8 font-mono text-sm text-nexora-muted">
                Chargement de la conversation...
              </div>
            ) : detail ? (
              <>
                <div className="nexora-panel space-y-4 rounded-2xl p-5">
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-nexora-border pb-3">
                    <div>
                      <h2 className="text-lg font-semibold text-white">
                        {detail.conversation.title}
                      </h2>
                      <p className="font-mono text-xs text-nexora-muted">
                        {detail.conversation.context_summary || "En attente d'analyse"}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleGenerateReport()}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-violet/50 bg-nexora-violet/15 px-3 py-1.5 font-mono text-xs text-nexora-violet hover:bg-nexora-violet/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      Rapport factuel d&apos;Awa
                    </button>
                  </div>

                  {/* Fil de messages */}
                  <div className="max-h-[460px] space-y-4 overflow-y-auto pr-1">
                    {detail.messages.length === 0 ? (
                      <p className="text-sm text-nexora-muted">
                        Aucun message pour l&apos;instant. Soumettez votre objectif ci-dessous.
                      </p>
                    ) : (
                      detail.messages.map((msg) => {
                        const isCeo = msg.sender_type === "ceo";
                        const payload = msg.structured_payload;
                        const proposals = payload.proposed_missions ?? [];
                        const modeLabel = payload.planner_mode
                          ? (PLANNER_MODE_LABELS[payload.planner_mode] ?? "Coordination")
                          : null;

                        return (
                          <div
                            key={msg.id}
                            className={`rounded-2xl border p-4 ${
                              isCeo
                                ? "ml-6 border-nexora-amber/40 bg-nexora-amber/5"
                                : "mr-4 border-nexora-cyan/40 bg-nexora-bg/80"
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px]">
                              <span className={isCeo ? "text-nexora-amber" : "text-nexora-cyan"}>
                                {isCeo ? "FOUNDER & CEO" : "AWA · SECRÉTAIRE GÉNÉRALE"}
                              </span>
                              <div className="flex items-center gap-2">
                                {!isCeo && modeLabel ? (
                                  <span className="rounded-full border border-nexora-border px-2 py-0.5 text-[10px] text-nexora-muted">
                                    {modeLabel}
                                  </span>
                                ) : null}
                                <span className="text-nexora-muted">
                                  {new Date(msg.created_at).toLocaleTimeString("fr-FR")}
                                </span>
                              </div>
                            </div>

                            <p className="mt-2 whitespace-pre-wrap text-sm text-nexora-text">
                              {msg.content}
                            </p>

                            {!isCeo && proposals.length > 0 ? (
                              <div className="mt-4 space-y-2.5 border-t border-nexora-border/70 pt-3">
                                <p className="flex items-center gap-1.5 font-mono text-xs text-nexora-cyan">
                                  <Sparkles className="h-3.5 w-3.5" />
                                  Plan structuré proposé ({proposals.length} mission(s))
                                </p>
                                <div className="grid gap-2 sm:grid-cols-2">
                                  {proposals.map((draft) => (
                                    <div
                                      key={draft.ref_index}
                                      className="rounded-xl border border-nexora-border bg-nexora-panel/70 p-3 text-xs"
                                    >
                                      <p className="font-semibold text-white">{draft.title}</p>
                                      <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                                        {draft.department_slug} → {draft.assigned_agent_slug}
                                      </p>
                                      {draft.requires_ceo_approval ? (
                                        <span className="mt-1.5 inline-block rounded-full border border-nexora-amber/50 px-2 py-0.5 font-mono text-[10px] text-nexora-amber">
                                          Approbation CEO requise
                                        </span>
                                      ) : null}
                                    </div>
                                  ))}
                                </div>

                                {payload.dispatched ? (
                                  <span className="inline-flex items-center gap-1.5 font-mono text-xs text-nexora-emerald">
                                    <ClipboardCheck className="h-3.5 w-3.5" />
                                    Plan transformé en missions et délégué
                                  </span>
                                ) : (
                                  <button
                                    type="button"
                                    onClick={() => setDispatchingMsgId(msg.id)}
                                    className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-emerald/60 bg-nexora-emerald/15 px-3.5 py-1.5 font-mono text-xs text-nexora-emerald hover:bg-nexora-emerald/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                                  >
                                    <Bot className="h-3.5 w-3.5" />
                                    Créer et déléguer ces missions
                                  </button>
                                )}
                              </div>
                            ) : null}
                          </div>
                        );
                      })
                    )}
                    <div ref={messagesEndRef} />
                  </div>

                  {/* Formulaire d'envoi (textarea + Entrée pour envoyer) */}
                  <form
                    onSubmit={handleSendMessage}
                    className="space-y-1.5 border-t border-nexora-border pt-3"
                  >
                    <label
                      htmlFor="awa-message-input"
                      className="block font-mono text-[10px] text-nexora-muted"
                    >
                      Entrée pour envoyer · Maj+Entrée pour un retour à la ligne
                    </label>
                    <div className="flex items-end gap-2">
                      <textarea
                        id="awa-message-input"
                        aria-label="Message à Awa"
                        rows={2}
                        value={messageInput}
                        onChange={(e) => setMessageInput(e.target.value)}
                        onKeyDown={handleMessageKeyDown}
                        placeholder="Ex : Prépare une vidéo produit NEXORA et une campagne LinkedIn..."
                        className="flex-1 resize-y rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2.5 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      />
                      <button
                        type="submit"
                        disabled={sending}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2.5 font-mono text-xs font-medium text-nexora-cyan hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        <Send className="h-3.5 w-3.5" />
                        {sending ? "Analyse..." : "Envoyer"}
                      </button>
                    </div>
                  </form>
                </div>

                {/* Rapport factuel d'Awa */}
                {report ? (
                  <div className="nexora-panel space-y-2 rounded-2xl border-nexora-violet/50 p-5">
                    <h3 className="font-mono text-xs uppercase tracking-wider text-nexora-violet">
                      Rapport consolidé d&apos;Awa (
                      {new Date(report.generated_at).toLocaleString("fr-FR")})
                    </h3>
                    <p className="text-sm text-white">{report.factual_summary}</p>
                    {report.awaiting_ceo_approval.length > 0 ? (
                      <p className="font-mono text-xs text-nexora-amber">
                        Décisions en attente CEO :{" "}
                        {report.awaiting_ceo_approval.map((m) => m.title).join(", ")}
                      </p>
                    ) : null}
                  </div>
                ) : null}

                {/* Missions liées */}
                <div className="nexora-panel space-y-3 rounded-2xl p-5">
                  <div className="flex items-center justify-between">
                    <h3 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                      Missions issues de cette conversation ({detail.missions.length})
                    </h3>
                    <Link
                      href="/missions"
                      className="font-mono text-xs text-nexora-cyan hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      Toutes les missions →
                    </Link>
                  </div>
                  {detail.missions.length === 0 ? (
                    <p className="text-xs text-nexora-muted">
                      Aucune mission créée depuis cette conversation pour le moment.
                    </p>
                  ) : (
                    <div className="grid gap-2.5 sm:grid-cols-2">
                      {detail.missions.map((m) => (
                        <Link
                          key={m.id}
                          href={`/missions/${m.id}`}
                          className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3.5 transition hover:border-nexora-cyan/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate text-sm font-medium text-white">
                              {m.title}
                            </span>
                            <span className="shrink-0 rounded-full border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-cyan">
                              {MISSION_STATUS_LABELS[m.status] ?? m.status}
                            </span>
                          </div>
                          <p className="mt-1 font-mono text-[11px] text-nexora-muted">
                            {m.department_name} · {m.assigned_agent_name}
                          </p>
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              </>
            ) : null}
          </section>
        </div>
      </div>

      <ConfirmDialog
        open={dispatchingMsgId !== null}
        title="Confirmer la création et délégation des missions"
        description="Awa va créer les missions structurées et les assigner aux responsables de département concernés sans lancer d'exécution automatique."
        confirmLabel="Créer et déléguer"
        busy={dispatchingBusy}
        onConfirm={() => void confirmDispatchPlan()}
        onCancel={() => setDispatchingMsgId(null)}
      />
    </AppShell>
  );
}
