"use client";

import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Cpu,
  GitBranch,
  Layers,
  Lock,
  MessageSquare,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  AwaConversationDetailResponse,
  AwaConversationSummary,
  AwaDraftApproveResponse,
  AwaDraftListResponse,
  AwaLlmStatusResponse,
  AwaPlanDraftDetail,
  EventEnvelope,
  PlannedMissionDraft,
  RuntimeStatusResponse,
} from "@/lib/types";

interface AwaPlannerViewProps {
  userEmail: string;
}

const DRAFT_STATUS_BADGE: Record<string, string> = {
  NEEDS_CLARIFICATION: "border-nexora-amber/60 bg-nexora-amber/10 text-nexora-amber",
  PENDING_CEO_APPROVAL: "border-nexora-cyan/60 bg-nexora-cyan/10 text-nexora-cyan",
  APPROVED: "border-nexora-emerald/60 bg-nexora-emerald/10 text-nexora-emerald",
  REJECTED: "border-nexora-pink/60 bg-nexora-pink/10 text-nexora-pink",
};

const DRAFT_STATUS_LABEL: Record<string, string> = {
  NEEDS_CLARIFICATION: "À préciser",
  PENDING_CEO_APPROVAL: "En attente CEO",
  APPROVED: "Approuvé",
  REJECTED: "Refusé",
};

const COMPLEXITY_BADGE: Record<string, string> = {
  low: "border-nexora-emerald/40 text-nexora-emerald",
  medium: "border-nexora-cyan/40 text-nexora-cyan",
  high: "border-nexora-amber/50 text-nexora-amber",
  critical: "border-nexora-pink/60 text-nexora-pink",
};

const COMPLEXITY_LABEL: Record<string, string> = {
  low: "Faible",
  medium: "Moyenne",
  high: "Élevée",
  critical: "Critique",
};

const ASSESSMENT_LABEL: Record<string, string> = {
  valid: "Complète",
  ambiguous: "Ambiguë",
  incomplete: "Incomplète",
};

const ANALYSIS_STATE_LABEL: Record<string, string> = {
  initial: "Initialisée",
  clarifying: "Clarification",
  ready: "Prête",
  draft_generated: "Plan proposé",
  approved: "Approuvée",
  rejected: "Refusée",
};

const PLANNER_MODE_LABEL: Record<string, string> = {
  controlled_simulation: "Assisté",
  structured_planner: "Structuré",
  ai_gateway: "Assistant IA",
  antigravity_llm: "Assistant IA",
  antigravity_runtime: "Orchestration",
};

const TURN_TYPE_LABEL: Record<string, string> = {
  new_request: "Nouvelle demande",
  clarification: "Précision",
  correction: "Correction",
  scope_change: "Périmètre",
  plan_generation: "Génération de plan",
};

function computeExecutionWaves(missions: PlannedMissionDraft[]): PlannedMissionDraft[][] {
  if (!missions.length) return [];
  const byIdx = new Map<number, PlannedMissionDraft>();
  missions.forEach((m) => byIdx.set(m.ref_index, m));
  const depthMemo = new Map<number, number>();
  const visiting = new Set<number>();

  const getDepth = (idx: number): number => {
    const cached = depthMemo.get(idx);
    if (cached !== undefined) return cached;
    if (visiting.has(idx)) return 0;
    visiting.add(idx);
    const mission = byIdx.get(idx);
    let depth = 0;
    if (mission) {
      for (const dep of mission.depends_on_indices) {
        if (byIdx.has(dep)) {
          depth = Math.max(depth, getDepth(dep) + 1);
        }
      }
    }
    visiting.delete(idx);
    depthMemo.set(idx, depth);
    return depth;
  };

  const waves = new Map<number, PlannedMissionDraft[]>();
  for (const m of missions) {
    const d = getDepth(m.ref_index);
    const bucket = waves.get(d) ?? [];
    bucket.push(m);
    waves.set(d, bucket);
  }
  return Array.from(waves.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([, items]) => items.sort((a, b) => a.ref_index - b.ref_index));
}

function formatMonthlyCost(usage: AwaLlmStatusResponse["monthly_usage"]): string {
  const status = usage?.cost_status;
  const cost = usage?.estimated_cost_usd;
  if (status === "no_usage") return "aucun usage";
  if (status === "local_free") return "local (0 USD)";
  if (cost === null || cost === undefined || status === "unavailable") {
    return "coût indisponible";
  }
  const amount = `${cost.toFixed(4)} USD`;
  if (status === "estimated") return `${amount} (estimé)`;
  if (status === "partial") return `≥ ${amount} (partiel, coûts inconnus exclus)`;
  return `${amount} (connu)`;
}

const PROTECTION_LABEL: Record<string, string> = {
  disabled: "protection budgétaire : désactivée",
  usd: "protection : budget USD",
  tokens: "protection : limite de tokens",
  "usd+tokens": "protection : budget USD + tokens",
};

export function AwaPlannerView({ userEmail }: AwaPlannerViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const detailRequestSeq = useRef(0);
  const selectedDraftRef = useRef<AwaPlanDraftDetail | null>(null);
  const selectedConvIdRef = useRef<string | null>(null);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const convEndRef = useRef<HTMLDivElement | null>(null);

  const [activeMode, setActiveMode] = useState<"direct" | "conversational">("direct");

  const [llmStatus, setLlmStatus] = useState<AwaLlmStatusResponse | null>(null);
  const [runtimeStatus, setRuntimeStatus] = useState<RuntimeStatusResponse | null>(null);
  const [conversations, setConversations] = useState<AwaConversationSummary[]>([]);
  const [selectedConvId, setSelectedConvId] = useState<string | null>(null);
  selectedConvIdRef.current = selectedConvId;
  const [convDetail, setConvDetail] = useState<AwaConversationDetailResponse | null>(null);
  const [convTitleInput, setConvTitleInput] = useState("");
  const [convInitialInput, setConvInitialInput] = useState("");
  const [convReplyInput, setConvReplyInput] = useState("");
  const [convBusy, setConvBusy] = useState(false);

  const [draftsData, setDraftsData] = useState<AwaDraftListResponse | null>(null);
  const [selectedDraftId, setSelectedDraftId] = useState<string | null>(null);
  const [selectedDraft, setSelectedDraft] = useState<AwaPlanDraftDetail | null>(null);
  selectedDraftRef.current = selectedDraft;

  const [titleInput, setTitleInput] = useState("");
  const [requestInput, setRequestInput] = useState("");
  const [contextInput, setContextInput] = useState("");
  // Audit integrity: never prefill a CEO decision reason!
  const [decisionReason, setDecisionReason] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [pendingDecision, setPendingDecision] = useState<{
    draftId: string;
    action: "approve" | "reject";
  } | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [lastApprovedResult, setLastApprovedResult] =
    useState<AwaDraftApproveResponse | null>(null);

  const loadLlmAndConversations = useCallback(async () => {
    const warnings: string[] = [];
    const [statusRes, convsRes, rtRes] = await Promise.allSettled([
      apiRequest<AwaLlmStatusResponse>("/api/awa/llm/status"),
      apiRequest<AwaConversationSummary[]>("/api/awa/conversations"),
      apiRequest<RuntimeStatusResponse>("/api/runtime/status"),
    ]);

    if (statusRes.status === "fulfilled" && statusRes.value) {
      setLlmStatus(statusRes.value);
    } else if (statusRes.status === "rejected") {
      warnings.push("Statut du moteur IA momentanément indisponible.");
    }

    if (convsRes.status === "fulfilled" && Array.isArray(convsRes.value)) {
      setConversations(convsRes.value);
    } else if (convsRes.status === "rejected") {
      const err = convsRes.reason;
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      warnings.push("Historique des échanges guidés inaccessible.");
    }

    if (rtRes.status === "fulfilled" && rtRes.value) {
      setRuntimeStatus(rtRes.value);
    } else if (rtRes.status === "rejected") {
      warnings.push("État du moteur d'exécution indisponible.");
    }

    setWarning(warnings.length > 0 ? warnings.join(" ") : null);
  }, []);

  const loadConversationDetail = useCallback(async (conversationId: string) => {
    const seq = ++detailRequestSeq.current;
    setError(null);
    try {
      const detailRes = await apiRequest<AwaConversationDetailResponse>(
        `/api/awa/conversations/${conversationId}`,
      );
      if (seq !== detailRequestSeq.current) return;
      setConvDetail(detailRes);
      if (detailRes.drafts.length > 0) {
        setSelectedDraft(detailRes.drafts[0]);
        setSelectedDraftId(detailRes.drafts[0].id);
      } else {
        setSelectedDraft(null);
        setSelectedDraftId(null);
      }
    } catch (err) {
      if (seq !== detailRequestSeq.current) return;
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setConvDetail((prev) => (prev?.conversation.id === conversationId ? prev : null));
      setSelectedDraft((prev) => (prev?.conversation_id === conversationId ? prev : null));
      if (selectedDraftRef.current?.conversation_id !== conversationId) {
        setSelectedDraftId(null);
      }
      setError(err instanceof ApiError ? err.message : "Impossible de charger la conversation.");
    }
  }, []);

  const loadDrafts = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      const params = new URLSearchParams();
      if (statusFilter) params.set("status", statusFilter);
      try {
        const qs = params.toString();
        const res = await apiRequest<AwaDraftListResponse>(
          qs ? `/api/awa/drafts?${qs}` : "/api/awa/drafts",
        );
        setDraftsData(res);
        setSelectedDraft((prev) => {
          if (prev) {
            const updated = res.items.find((item) => item.id === prev.id);
            return updated ?? prev;
          }
          return selectedConvIdRef.current ? null : (res.items[0] ?? null);
        });
        setSelectedDraftId((prev) =>
          prev ?? (selectedConvIdRef.current ? null : (res.items[0]?.id ?? null)),
        );
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          routerRef.current.push("/login");
          routerRef.current.refresh();
          return;
        }
        setError(
          err instanceof ApiError ? err.message : "Impossible de charger les brouillons Awa.",
        );
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [statusFilter],
  );

  useEffect(() => {
    void loadDrafts(false);
    void loadLlmAndConversations();
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadDrafts, loadLlmAndConversations]);

  useEffect(() => {
    if (!draftsData || !selectedDraftId) return;
    const match = draftsData.items.find((d) => d.id === selectedDraftId);
    if (match) setSelectedDraft(match);
  }, [draftsData, selectedDraftId]);

  useEffect(() => {
    if (selectedConvId && activeMode === "conversational") {
      void loadConversationDetail(selectedConvId);
    }
  }, [activeMode, loadConversationDetail, selectedConvId]);

  useEffect(() => {
    if (convDetail?.messages.length && typeof convEndRef.current?.scrollIntoView === "function") {
      convEndRef.current.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [convDetail?.messages.length, selectedConvId]);

  const handleSseEvent = useCallback(
    (event: EventEnvelope) => {
      if (event.type.startsWith("awa.")) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadDrafts(true);
          void loadLlmAndConversations();
          if (selectedConvIdRef.current) {
            void loadConversationDetail(selectedConvIdRef.current);
          }
        }, 300);
      }
    },
    [loadConversationDetail, loadDrafts, loadLlmAndConversations],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleSseEvent,
  });

  async function handleAnalyzeSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setLastApprovedResult(null);

    if (requestInput.trim().length < 2) {
      setError("Veuillez saisir une demande pour Awa.");
      return;
    }

    setAnalyzing(true);
    try {
      const created = await apiRequest<AwaPlanDraftDetail>("/api/awa/analyze", {
        method: "POST",
        timeoutMs: 120000,
        body: {
          title: titleInput.trim() || null,
          ceo_request: requestInput.trim(),
          conversation_context: contextInput.trim(),
          use_runtime: false,
        },
      });
      setTitleInput("");
      setRequestInput("");
      setContextInput("");
      setSelectedDraftId(created.id);
      setSelectedDraft(created);
      await loadDrafts(true);
      setNotice(
        created.status === "NEEDS_CLARIFICATION"
          ? "Awa signale une demande ambiguë ou incomplète et demande des précisions."
          : `Brouillon structuré généré (${created.analysis.proposed_missions?.length ?? 0} mission(s)). En attente de décision CEO.`,
      );
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Échec de l'analyse d'Awa.");
    } finally {
      setAnalyzing(false);
    }
  }

  async function handleCreateLlmConversation(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (convTitleInput.trim().length < 2) {
      setError("Veuillez saisir un titre de conversation (2 caractères min.).");
      return;
    }
    setConvBusy(true);
    try {
      const detailRes = await apiRequest<AwaConversationDetailResponse>(
        "/api/awa/conversations",
        {
          method: "POST",
          timeoutMs: 120000,
          body: {
            title: convTitleInput.trim(),
            initial_message: convInitialInput.trim() || null,
            generate_plan: false,
          },
        },
      );
      setConvTitleInput("");
      setConvInitialInput("");
      setSelectedConvId(detailRes.conversation.id);
      detailRequestSeq.current += 1;
      setConvDetail(detailRes);
      if (detailRes.drafts.length > 0) {
        setSelectedDraft(detailRes.drafts[0]);
        setSelectedDraftId(detailRes.drafts[0].id);
      } else {
        setSelectedDraft(null);
        setSelectedDraftId(null);
      }
      await loadLlmAndConversations();
      await loadDrafts(true);
      setNotice("Dialogue guidé avec Awa initialisé.");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(
        err instanceof ApiError ? err.message : "Impossible de démarrer le dialogue avec Awa.",
      );
    } finally {
      setConvBusy(false);
    }
  }

  async function sendConversationalTurn(generatePlan: boolean) {
    if (!selectedConvId) return;
    if (convReplyInput.trim().length < 2 && !generatePlan) {
      setError("Veuillez saisir un message ou une précision pour Awa.");
      return;
    }
    const content =
      convReplyInput.trim() || "Génère le plan structuré complet à partir de nos échanges.";
    setError(null);
    setNotice(null);
    setConvBusy(true);
    try {
      const updated = await apiRequest<AwaConversationDetailResponse>(
        `/api/awa/conversations/${selectedConvId}/messages`,
        {
          method: "POST",
          timeoutMs: 120000,
          body: {
            content,
            generate_plan: generatePlan,
          },
        },
      );
      setConvReplyInput("");
      detailRequestSeq.current += 1;
      setConvDetail(updated);
      if (updated.drafts.length > 0) {
        setSelectedDraft(updated.drafts[0]);
        setSelectedDraftId(updated.drafts[0].id);
      } else {
        setSelectedDraft(null);
        setSelectedDraftId(null);
      }
      await loadLlmAndConversations();
      await loadDrafts(true);
      setNotice(
        updated.conversation.analysis_state === "clarifying"
          ? "Awa demande des précisions complémentaires avant de finaliser le plan."
          : "Plan mis à jour par Awa et prêt pour validation CEO.",
      );
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(
        err instanceof ApiError
          ? err.message
          : "Erreur du moteur d'analyse lors de la conversation.",
      );
    } finally {
      setConvBusy(false);
    }
  }

  function requestDecision(draftId: string, action: "approve" | "reject") {
    setError(null);
    if (action === "reject" && decisionReason.trim().length < 3) {
      setError("Veuillez indiquer un motif clair (3 caractères min.) avant de refuser ce plan.");
      return;
    }
    setPendingDecision({ draftId, action });
  }

  async function executeDecision() {
    if (!pendingDecision) return;
    if (pendingDecision.action === "reject" && decisionReason.trim().length < 3) {
      setPendingDecision(null);
      setError("Un motif explicite est requis pour refuser ce brouillon.");
      return;
    }
    setDecisionBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (pendingDecision.action === "approve") {
        const res = await apiRequest<AwaDraftApproveResponse>(
          `/api/awa/drafts/${pendingDecision.draftId}/approve`,
          {
            method: "POST",
            body: {
              reason: decisionReason.trim() || "Plan validé par le CEO.",
              project_skills_to_workspaces: true,
            },
          },
        );
        setSelectedDraft(res.draft);
        setLastApprovedResult(res);
        setDecisionReason("");
        setNotice(
          `Brouillon approuvé : ${res.created_missions.length} mission(s) créée(s) sans exécution automatique (${res.projected_skills_count} compétence(s) projetée(s)).`,
        );
      } else {
        const rejected = await apiRequest<AwaPlanDraftDetail>(
          `/api/awa/drafts/${pendingDecision.draftId}/reject`,
          {
            method: "POST",
            body: {
              reason: decisionReason.trim(),
            },
          },
        );
        setSelectedDraft(rejected);
        setLastApprovedResult(null);
        setDecisionReason("");
        setNotice("Brouillon refusé par le CEO. Aucune mission créée.");
      }
      await loadDrafts(true);
      if (selectedConvId) {
        await loadConversationDetail(selectedConvId);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Décision CEO refusée.");
    } finally {
      setPendingDecision(null);
      setDecisionBusy(false);
    }
  }

  function handleAnswerClarification(question: string) {
    if (!selectedDraft) return;
    setActiveMode("conversational");
    if (selectedDraft.conversation_id) {
      setSelectedConvId(selectedDraft.conversation_id);
      setConvReplyInput(`Précision concernant « ${question} » : `);
      setNotice("Question pré-remplie dans la conversation active.");
    } else {
      setConvTitleInput(selectedDraft.title);
      setConvInitialInput(
        `Demande initiale : ${selectedDraft.ceo_request}\nRéponse à « ${question} » : `,
      );
      setNotice("Brouillon transféré en planification guidée pour répondre à Awa.");
    }
  }

  const counts = draftsData?.counts_by_status ?? {};
  const executionWaves = computeExecutionWaves(selectedDraft?.analysis.proposed_missions ?? []);

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Planification guidée · Secrétariat Général
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Sparkles className="h-5 w-5 text-nexora-cyan" />
              Planification &amp; Brouillons de Missions
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Awa structure vos objectifs en plusieurs étapes, associe vos compétences approuvées et soumet chaque plan à votre validation CEO.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {llmStatus ? (
              <div
                data-testid="awa-llm-status"
                className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]"
              >
                <span className="inline-flex items-center gap-1.5 rounded-full border border-nexora-cyan/40 bg-nexora-cyan/10 px-3 py-1 text-nexora-cyan">
                  <Cpu className="h-3 w-3" />
                  {llmStatus.provider} · {llmStatus.model} · effort {llmStatus.effort} (
                  {llmStatus.planning_llm_enabled ? "Actif" : "Désactivé"})
                </span>
                <span className="rounded-full border border-nexora-border px-3 py-1 text-nexora-muted">
                  {(llmStatus.monthly_usage?.total_tokens ?? 0).toLocaleString("fr-FR")} tok/mois
                  {llmStatus.monthly_token_limit
                    ? ` / ${llmStatus.monthly_token_limit.toLocaleString("fr-FR")}`
                    : " (sans limite)"}
                </span>
                <span className="rounded-full border border-nexora-border px-3 py-1 text-nexora-muted">
                  Coût mensuel : {formatMonthlyCost(llmStatus.monthly_usage)}
                  {llmStatus.monthly_budget_usd
                    ? ` · budget ${llmStatus.monthly_budget_usd.toFixed(2)} USD`
                    : " · budget non défini"}
                </span>
                <span
                  className={`rounded-full border px-3 py-1 ${
                    llmStatus.budget_protection && llmStatus.budget_protection !== "disabled"
                      ? "border-nexora-emerald/40 text-nexora-emerald"
                      : "border-nexora-amber/50 text-nexora-amber"
                  }`}
                >
                  {PROTECTION_LABEL[llmStatus.budget_protection ?? "disabled"] ??
                    llmStatus.budget_protection}
                </span>
              </div>
            ) : null}
            {runtimeStatus ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-nexora-violet/40 bg-nexora-violet/10 px-3 py-1 font-mono text-[11px] text-nexora-violet">
                Moteur : {runtimeStatus.binary_present ? "prêt" : "non détecté"} ·{" "}
                {runtimeStatus.runtime_enabled ? "actif" : "verrouillé"}
              </span>
            ) : null}
            <span className="inline-flex items-center gap-1.5 rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-3 py-1 font-mono text-[11px] text-nexora-emerald">
              <Lock className="h-3 w-3" />
              Mode strict · Exécution auto désactivée
            </span>
            <Link
              href="/awa"
              className="rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-nexora-muted hover:border-nexora-cyan/50 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              Mode rapide →
            </Link>
          </div>
        </div>

        {/* Sélecteur de mode */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveMode("direct")}
            className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2 font-mono text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
              activeMode === "direct"
                ? "border-nexora-cyan bg-nexora-cyan/15 text-nexora-cyan"
                : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            Analyse directe &amp; Brouillons
          </button>
          <button
            type="button"
            onClick={() => setActiveMode("conversational")}
            className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2 font-mono text-xs transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
              activeMode === "conversational"
                ? "border-nexora-violet bg-nexora-violet/20 text-white"
                : "border-nexora-border bg-nexora-panel text-nexora-muted hover:text-white"
            }`}
          >
            <MessageSquare className="h-3.5 w-3.5" />
            Dialogue guidé ({conversations.length})
          </button>
        </div>

        {/* KPIs brouillons */}
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              label: "En validation CEO",
              value: counts.PENDING_CEO_APPROVAL ?? 0,
              tone: "text-nexora-cyan",
            },
            {
              label: "À préciser",
              value: counts.NEEDS_CLARIFICATION ?? 0,
              tone: "text-nexora-amber",
            },
            {
              label: "Approuvés (CEO)",
              value: counts.APPROVED ?? 0,
              tone: "text-nexora-emerald",
            },
            {
              label: "Refusés",
              value: counts.REJECTED ?? 0,
              tone: "text-nexora-pink",
            },
          ].map((kpi) => (
            <div key={kpi.label} className="nexora-panel rounded-2xl p-4">
              <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                {kpi.label}
              </p>
              <p className={`mt-1 text-2xl font-semibold ${kpi.tone}`}>{kpi.value}</p>
            </div>
          ))}
        </section>

        {warning ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-2xl border border-nexora-amber/50 bg-nexora-amber/10 p-3.5 text-xs text-nexora-amber"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{warning}</span>
          </div>
        ) : null}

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
          <aside className="space-y-4 lg:col-span-5">
            {activeMode === "conversational" ? (
              <>
                <form
                  onSubmit={handleCreateLlmConversation}
                  className="nexora-panel space-y-3 rounded-2xl p-4"
                >
                  <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-violet">
                    <MessageSquare className="h-4 w-4" />
                    Nouveau dialogue guidé avec Awa
                  </h2>
                  <div>
                    <label htmlFor="planner-conv-title" className="sr-only">
                      Titre du dialogue
                    </label>
                    <input
                      id="planner-conv-title"
                      type="text"
                      aria-label="Titre de la conversation Awa"
                      value={convTitleInput}
                      onChange={(e) => setConvTitleInput(e.target.value)}
                      placeholder="Ex : Lancement SaaS B2B Q1"
                      className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus:border-nexora-violet focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    />
                  </div>
                  <div>
                    <label htmlFor="planner-conv-init" className="sr-only">
                      Message initial pour Awa
                    </label>
                    <textarea
                      id="planner-conv-init"
                      aria-label="Message initial pour Awa"
                      rows={3}
                      value={convInitialInput}
                      onChange={(e) => setConvInitialInput(e.target.value)}
                      placeholder="Décrivez votre objectif complexe (optionnel pour démarrer à vide)..."
                      className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus:border-nexora-violet focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={convBusy}
                    className="w-full rounded-xl border border-nexora-violet bg-nexora-violet/20 px-4 py-2 font-mono text-xs font-medium text-white transition hover:bg-nexora-violet/35 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    {convBusy ? "Awa analyse..." : "Démarrer le dialogue guidé"}
                  </button>
                </form>

                <section className="nexora-panel space-y-2.5 rounded-2xl p-4">
                  <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                    Historique des dialogues ({conversations.length})
                  </h2>
                  {conversations.length === 0 ? (
                    <p className="py-4 text-center text-xs text-nexora-muted">
                      Aucun dialogue guidé enregistré.
                    </p>
                  ) : (
                    <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                      {conversations.map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => {
                            if (c.id !== selectedConvId) {
                              detailRequestSeq.current += 1;
                              setConvDetail(null);
                              setSelectedDraft(null);
                              setSelectedDraftId(null);
                              setLastApprovedResult(null);
                              setSelectedConvId(c.id);
                            }
                          }}
                          className={`w-full rounded-xl border p-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                            selectedConvId === c.id
                              ? "border-nexora-violet bg-nexora-panelSoft"
                              : "border-nexora-border bg-nexora-bg/60 hover:border-white/30"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate text-xs font-semibold text-white">
                              {c.title}
                            </span>
                            <span className="shrink-0 rounded-full border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-cyan">
                              {ANALYSIS_STATE_LABEL[c.analysis_state] ?? c.analysis_state}
                            </span>
                          </div>
                          <p className="mt-1 font-mono text-[10px] text-nexora-muted">
                            {c.message_count} msg · {c.drafts_count} brouillon(s)
                          </p>
                        </button>
                      ))}
                    </div>
                  )}
                </section>
              </>
            ) : (
              <form
                onSubmit={handleAnalyzeSubmit}
                className="nexora-panel space-y-3 rounded-2xl p-4"
              >
                <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                  <Bot className="h-4 w-4" />
                  Soumettre une demande à Awa
                </h2>
                <div>
                  <label htmlFor="planner-draft-title" className="sr-only">
                    Titre du brouillon
                  </label>
                  <input
                    id="planner-draft-title"
                    type="text"
                    aria-label="Titre du brouillon"
                    value={titleInput}
                    onChange={(e) => setTitleInput(e.target.value)}
                    placeholder="Titre court (optionnel)"
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                </div>
                <div>
                  <label htmlFor="planner-draft-req" className="sr-only">
                    Demande CEO en langage naturel
                  </label>
                  <textarea
                    id="planner-draft-req"
                    aria-label="Demande CEO en langage naturel"
                    rows={4}
                    value={requestInput}
                    onChange={(e) => setRequestInput(e.target.value)}
                    placeholder="Ex : Concevoir une API sécurisée avec tests, puis produire une vidéo B2B et une campagne LinkedIn."
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                </div>
                <div>
                  <label htmlFor="planner-draft-ctx" className="sr-only">
                    Contexte additionnel
                  </label>
                  <input
                    id="planner-draft-ctx"
                    type="text"
                    aria-label="Contexte additionnel"
                    value={contextInput}
                    onChange={(e) => setContextInput(e.target.value)}
                    placeholder="Contraintes ou contexte complémentaire (optionnel)"
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                </div>
                <button
                  type="submit"
                  disabled={analyzing}
                  className="w-full rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  {analyzing ? "Analyse en cours..." : "Analyser et générer un brouillon"}
                </button>
              </form>
            )}

            <section className="nexora-panel space-y-3 rounded-2xl p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  Brouillons ({draftsData?.items.length ?? 0})
                </h2>
                <div className="flex items-center gap-2">
                  <select
                    aria-label="Filtrer les brouillons par statut"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    className="rounded-lg border border-nexora-border bg-nexora-bg px-2 py-1 text-[11px] text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    <option value="">Tous statuts</option>
                    <option value="PENDING_CEO_APPROVAL">En attente CEO</option>
                    <option value="NEEDS_CLARIFICATION">À préciser</option>
                    <option value="APPROVED">Approuvé</option>
                    <option value="REJECTED">Refusé</option>
                  </select>
                  <button
                    type="button"
                    onClick={() => void loadDrafts(false)}
                    className="rounded-lg border border-nexora-border p-1.5 text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    aria-label="Actualiser les brouillons"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
                  </button>
                </div>
              </div>

              {loading && !draftsData ? (
                <p className="py-6 text-center text-xs text-nexora-muted">Chargement...</p>
              ) : !draftsData || draftsData.items.length === 0 ? (
                <p className="py-6 text-center text-xs text-nexora-muted">
                  Aucun brouillon enregistré. Soumettez une demande ci-dessus.
                </p>
              ) : (
                <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
                  {draftsData.items.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setSelectedDraftId(item.id);
                        setSelectedDraft(item);
                        setLastApprovedResult(null);
                      }}
                      className={`w-full rounded-xl border p-3 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
                        selectedDraft?.id === item.id
                          ? "border-nexora-cyan bg-nexora-panelSoft"
                          : "border-nexora-border bg-nexora-bg/60 hover:border-nexora-violet/50"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="line-clamp-1 text-xs font-semibold text-white">
                          {item.title}
                        </span>
                        <span
                          className={`shrink-0 rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                            DRAFT_STATUS_BADGE[item.status] ?? ""
                          }`}
                        >
                          {DRAFT_STATUS_LABEL[item.status] ?? item.status}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-[11px] text-nexora-muted">
                        {item.ceo_request}
                      </p>
                      <div className="mt-2 flex flex-wrap gap-2 font-mono text-[10px] text-nexora-muted">
                        <span>
                          Complexité :{" "}
                          {COMPLEXITY_LABEL[item.overall_complexity] ?? item.overall_complexity}
                        </span>
                        <span>· {item.analysis.proposed_missions?.length ?? 0} mission(s)</span>
                        <span>· {item.selected_approved_skills.length} compétence(s)</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </section>
          </aside>

          {/* Colonne droite */}
          <section className="space-y-4 lg:col-span-7">
            {activeMode === "conversational" ? (
              <div className="nexora-panel space-y-4 rounded-2xl p-5">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-nexora-border pb-3">
                  <div>
                    <h2 className="text-base font-semibold text-white">
                      {convDetail
                        ? convDetail.conversation.title
                        : "Dialogue guidé avec Awa"}
                    </h2>
                    <p className="font-mono text-[11px] text-nexora-muted">
                      {convDetail
                        ? `État : ${ANALYSIS_STATE_LABEL[convDetail.conversation.analysis_state] ?? convDetail.conversation.analysis_state} · ${convDetail.conversation.context_summary || "Contexte initialisé"}`
                        : "Sélectionnez ou démarrez un dialogue pour affiner votre plan avec Awa."}
                    </p>
                  </div>
                  {convBusy ? (
                    <span className="animate-pulse rounded-full border border-nexora-cyan/50 bg-nexora-cyan/10 px-3 py-1 font-mono text-[11px] text-nexora-cyan">
                      Awa analyse...
                    </span>
                  ) : null}
                </div>

                {convDetail ? (
                  <>
                    <div className="max-h-72 space-y-3 overflow-y-auto pr-1">
                      {convDetail.messages.length === 0 ? (
                        <p className="text-xs text-nexora-muted">
                          Envoyez votre premier message pour lancer l&apos;analyse guidée.
                        </p>
                      ) : (
                        convDetail.messages.map((m) => {
                          const isCeo = m.sender_type === "ceo";
                          const turnLabel =
                            TURN_TYPE_LABEL[m.structured_payload?.turn_type ?? ""] ?? null;
                          return (
                            <div
                              key={m.id}
                              className={`rounded-xl border p-3 text-xs ${
                                isCeo
                                  ? "ml-6 border-nexora-amber/40 bg-nexora-amber/5"
                                  : "mr-4 border-nexora-cyan/40 bg-nexora-bg/80"
                              }`}
                            >
                              <div className="flex items-center justify-between font-mono text-[10px]">
                                <span className={isCeo ? "text-nexora-amber" : "text-nexora-cyan"}>
                                  {isCeo ? "FOUNDER & CEO" : "AWA · PLANIFICATION GUIDÉE"}
                                </span>
                                <div className="flex items-center gap-2">
                                  {turnLabel ? (
                                    <span className="rounded-full border border-nexora-border px-2 py-0.5 text-nexora-muted">
                                      {turnLabel}
                                    </span>
                                  ) : null}
                                  <span className="text-nexora-muted">
                                    {new Date(m.created_at).toLocaleTimeString("fr-FR")}
                                  </span>
                                </div>
                              </div>
                              <p className="mt-1.5 whitespace-pre-wrap text-nexora-text">
                                {m.content}
                              </p>
                              {!isCeo && m.structured_payload?.reasoning_explanation ? (
                                <p className="mt-2 border-t border-nexora-border/60 pt-1.5 text-[11px] text-nexora-muted">
                                  Raisonnement : {m.structured_payload.reasoning_explanation}
                                </p>
                              ) : null}
                            </div>
                          );
                        })
                      )}
                      <div ref={convEndRef} />
                    </div>

                    <div className="space-y-2 border-t border-nexora-border pt-3">
                      <label htmlFor="planner-conv-reply" className="sr-only">
                        Répondre ou affiner avec Awa
                      </label>
                      <textarea
                        id="planner-conv-reply"
                        aria-label="Répondre ou affiner avec Awa"
                        rows={2}
                        value={convReplyInput}
                        onChange={(e) => setConvReplyInput(e.target.value)}
                        placeholder="Répondez aux questions d'Awa, corrigez un point ou ajustez le périmètre..."
                        className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      />
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={convBusy}
                          onClick={() => void sendConversationalTurn(false)}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3.5 py-2 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                        >
                          <Send className="h-3.5 w-3.5" />
                          Envoyer à Awa
                        </button>
                        <button
                          type="button"
                          disabled={convBusy}
                          onClick={() => void sendConversationalTurn(true)}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-violet/60 bg-nexora-violet/20 px-3.5 py-2 font-mono text-xs text-white hover:bg-nexora-violet/35 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          Générer / Affiner le plan
                        </button>
                      </div>
                    </div>
                  </>
                ) : null}
              </div>
            ) : null}

            {!selectedDraft ? (
              <div className="nexora-panel rounded-2xl p-10 text-center text-sm text-nexora-muted">
                Sélectionnez un brouillon ou soumettez une demande pour inspecter le plan structuré d&apos;Awa.
              </div>
            ) : (
              <div className="nexora-panel space-y-5 rounded-2xl p-5">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-nexora-border pb-4">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${
                          DRAFT_STATUS_BADGE[selectedDraft.status] ?? ""
                        }`}
                      >
                        {DRAFT_STATUS_LABEL[selectedDraft.status] ?? selectedDraft.status}
                      </span>
                      <span
                        className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${
                          COMPLEXITY_BADGE[selectedDraft.overall_complexity] ?? ""
                        }`}
                      >
                        Complexité :{" "}
                        {COMPLEXITY_LABEL[selectedDraft.overall_complexity] ??
                          selectedDraft.overall_complexity}
                      </span>
                      <span className="rounded-full border border-nexora-border px-2.5 py-0.5 font-mono text-[11px] text-nexora-muted">
                        Mode :{" "}
                        {PLANNER_MODE_LABEL[selectedDraft.planner_mode] ??
                          selectedDraft.planner_mode}
                        {selectedDraft.model_name ? ` (${selectedDraft.model_name})` : ""} ·
                        Confiance {Math.round(selectedDraft.confidence_score * 100)}%
                      </span>
                    </div>
                    <h2 className="mt-2 text-lg font-semibold text-white">
                      {selectedDraft.title}
                    </h2>
                    <p className="mt-1 text-xs text-nexora-muted">{selectedDraft.ceo_request}</p>
                    <div className="mt-2 flex flex-wrap items-center gap-2 font-mono text-[10px] text-nexora-muted">
                      <span>
                        Créé le {new Date(selectedDraft.created_at).toLocaleString("fr-FR")}
                      </span>
                      {selectedDraft.turn_type ? (
                        <span>
                          · Tour :{" "}
                          {TURN_TYPE_LABEL[selectedDraft.turn_type] ?? selectedDraft.turn_type}
                        </span>
                      ) : null}
                      {typeof selectedDraft.usage_stats?.total_tokens === "number" ? (
                        <span>· {selectedDraft.usage_stats.total_tokens} token(s)</span>
                      ) : null}
                      {selectedDraft.conversation_id ? (
                        <button
                          type="button"
                          onClick={() => {
                            setActiveMode("conversational");
                            setSelectedConvId(selectedDraft.conversation_id);
                          }}
                          className="rounded-lg border border-nexora-violet/50 px-2 py-0.5 text-nexora-violet hover:bg-nexora-violet/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                        >
                          Ouvrir la conversation source →
                        </button>
                      ) : null}
                    </div>
                  </div>
                </div>

                {/* Explication & Incertitudes */}
                {selectedDraft.analysis.reasoning_explanation ||
                (selectedDraft.analysis.uncertainties?.length ?? 0) > 0 ? (
                  <div className="space-y-1.5 rounded-xl border border-nexora-violet/40 bg-nexora-violet/5 p-3.5 text-xs">
                    {selectedDraft.analysis.reasoning_explanation ? (
                      <p className="text-nexora-text">
                        <span className="font-mono text-nexora-violet">Décisions d&apos;Awa : </span>
                        {selectedDraft.analysis.reasoning_explanation}
                      </p>
                    ) : null}
                    {(selectedDraft.analysis.uncertainties?.length ?? 0) > 0 ? (
                      <p className="text-nexora-amber">
                        Incertitudes signalées :{" "}
                        {selectedDraft.analysis.uncertainties?.join(" · ")}
                      </p>
                    ) : null}
                  </div>
                ) : null}

                {/* Clarification */}
                {selectedDraft.status === "NEEDS_CLARIFICATION" ? (
                  <div className="space-y-2 rounded-xl border border-nexora-amber/50 bg-nexora-amber/10 p-4 text-xs">
                    <p className="font-mono font-semibold text-nexora-amber">
                      Évaluation :{" "}
                      {ASSESSMENT_LABEL[selectedDraft.request_assessment] ??
                        selectedDraft.request_assessment}{" "}
                      — Précisions requises avant planification
                    </p>
                    {selectedDraft.missing_information.length > 0 ? (
                      <ul className="list-disc space-y-1 pl-5 text-nexora-text">
                        {selectedDraft.missing_information.map((m, i) => (
                          <li key={i}>{m}</li>
                        ))}
                      </ul>
                    ) : null}
                    {selectedDraft.clarification_questions.length > 0 ? (
                      <div>
                        <p className="mt-2 font-mono text-[11px] uppercase text-nexora-amber">
                          Questions posées au CEO :
                        </p>
                        <ul className="mt-1.5 space-y-2 text-white">
                          {selectedDraft.clarification_questions.map((q, i) => (
                            <li
                              key={i}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-nexora-amber/30 bg-nexora-bg/60 px-3 py-2"
                            >
                              <span>{q}</span>
                              <button
                                type="button"
                                onClick={() => handleAnswerClarification(q)}
                                className="shrink-0 rounded-lg border border-nexora-cyan/50 bg-nexora-cyan/10 px-2.5 py-1 font-mono text-[10px] text-nexora-cyan hover:bg-nexora-cyan/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                              >
                                Répondre à cette question
                              </button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {/* Objectifs, contraintes, livrables */}
                <div className="grid gap-3 text-xs md:grid-cols-3">
                  <div className="space-y-1.5 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
                    <p className="font-mono text-[11px] uppercase text-nexora-cyan">Objectifs</p>
                    {selectedDraft.objectives.length === 0 ? (
                      <p className="text-nexora-muted">Non extraits</p>
                    ) : (
                      <ul className="list-disc space-y-1 pl-4 text-nexora-text">
                        {selectedDraft.objectives.map((obj, idx) => (
                          <li key={idx}>{obj}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div className="space-y-1.5 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
                    <p className="font-mono text-[11px] uppercase text-nexora-amber">Contraintes</p>
                    {selectedDraft.constraints.length === 0 ? (
                      <p className="text-nexora-muted">Aucune contrainte explicite</p>
                    ) : (
                      <ul className="list-disc space-y-1 pl-4 text-nexora-text">
                        {selectedDraft.constraints.map((c, idx) => (
                          <li key={idx}>{c}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div className="space-y-1.5 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3">
                    <p className="font-mono text-[11px] uppercase text-nexora-emerald">Livrables</p>
                    {selectedDraft.deliverables.length === 0 ? (
                      <p className="text-nexora-muted">En attente</p>
                    ) : (
                      <ul className="list-disc space-y-1 pl-4 text-nexora-text">
                        {selectedDraft.deliverables.map((d, idx) => (
                          <li key={idx}>{d}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                {/* Compétences approuvées */}
                <div className="space-y-2.5 rounded-xl border border-nexora-border bg-nexora-bg/60 p-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 font-mono uppercase text-nexora-emerald">
                      <ShieldCheck className="h-4 w-4" />
                      Compétences approuvées ({selectedDraft.selected_approved_skills.length})
                    </span>
                    <span className="font-mono text-[11px] text-nexora-muted">
                      Domaines : {selectedDraft.required_competencies.join(", ") || "généraux"}
                    </span>
                  </div>

                  {selectedDraft.selected_approved_skills.length > 0 ? (
                    <div className="grid gap-2 sm:grid-cols-2">
                      {selectedDraft.selected_approved_skills.map((sk) => (
                        <div
                          key={sk.skill_id}
                          className="rounded-lg border border-nexora-emerald/40 bg-nexora-emerald/5 p-2.5"
                        >
                          <div className="flex items-center justify-between gap-2 font-mono text-[11px]">
                            <span className="font-semibold text-white">{sk.slug}</span>
                            <div className="flex items-center gap-2">
                              <span className="text-nexora-muted">{sk.domain}</span>
                              <span className="text-nexora-emerald">{sk.score_total}/100</span>
                            </div>
                          </div>
                          <p className="mt-1 text-[11px] text-nexora-muted">
                            {sk.selection_reason}
                          </p>
                          <p className="mt-1 font-mono text-[10px] text-nexora-muted/80">
                            Empreinte : {sk.sha256_digest?.slice(0, 12) ?? "—"}…
                          </p>
                        </div>
                      ))}
                    </div>
                  ) : null}

                  {selectedDraft.skill_gaps.length > 0 ? (
                    <div className="space-y-1.5 rounded-lg border border-nexora-amber/40 bg-nexora-amber/10 p-2.5 text-[11px] text-nexora-amber">
                      {selectedDraft.skill_gaps.map((g, i) => (
                        <p key={i}>⚠ {g}</p>
                      ))}
                      <Link
                        href="/skills"
                        className="inline-block font-mono text-[10px] text-nexora-cyan underline hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        Examiner et approuver des compétences →
                      </Link>
                    </div>
                  ) : null}
                </div>

                {/* Visualisation DAG des vagues avec flèches de dépendance */}
                {executionWaves.length > 0 ? (
                  <div className="space-y-3 rounded-xl border border-nexora-border bg-nexora-bg/60 p-4 text-xs">
                    <h3 className="flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-nexora-violet">
                      <GitBranch className="h-4 w-4" />
                      Graphe des dépendances ({executionWaves.length} vague(s) d&apos;exécution)
                    </h3>
                    <div className="flex flex-col gap-2.5 overflow-x-auto pb-1 lg:flex-row lg:items-stretch">
                      {executionWaves.map((wave, waveIdx) => (
                        <div key={waveIdx} className="flex flex-1 items-stretch gap-2">
                          <div className="min-w-[175px] flex-1 space-y-2 rounded-lg border border-nexora-border/80 bg-[#0d0e1f] p-2.5">
                            <p className="font-mono text-[10px] uppercase text-nexora-violet">
                              Vague {waveIdx + 1}
                            </p>
                            {wave.map((wm) => (
                              <div
                                key={wm.ref_index}
                                className="space-y-1 rounded-md border border-nexora-border/70 bg-nexora-bg/70 p-2"
                              >
                                <p className="font-mono text-[11px] font-semibold text-white">
                                  #{wm.ref_index + 1} · {wm.assigned_agent_slug.toUpperCase()}
                                </p>
                                <p className="line-clamp-1 text-[11px] text-nexora-muted">
                                  {wm.title}
                                </p>
                                {wm.depends_on_indices.length > 0 ? (
                                  <p className="flex items-center gap-1 font-mono text-[10px] text-nexora-amber">
                                    <svg
                                      width="12"
                                      height="10"
                                      viewBox="0 0 12 10"
                                      aria-hidden="true"
                                      className="shrink-0"
                                    >
                                      <path
                                        d="M11 5H2m0 0l3-3M2 5l3 3"
                                        fill="none"
                                        stroke="currentColor"
                                        strokeWidth="1.5"
                                        strokeLinecap="round"
                                        strokeLinejoin="round"
                                      />
                                    </svg>
                                    {wm.depends_on_indices.map((d) => `#${d + 1}`).join(", ")}
                                  </p>
                                ) : (
                                  <p className="font-mono text-[10px] text-nexora-emerald">
                                    Démarrage immédiat
                                  </p>
                                )}
                              </div>
                            ))}
                          </div>
                          {waveIdx < executionWaves.length - 1 ? (
                            <div
                              className="flex shrink-0 items-center justify-center text-nexora-violet/70"
                              aria-hidden="true"
                            >
                              <ArrowRight className="h-4 w-4 rotate-90 lg:rotate-0" />
                            </div>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}

                {/* Décomposition en missions */}
                <div className="space-y-3">
                  <h3 className="flex items-center gap-1.5 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                    <Layers className="h-4 w-4" />
                    Décomposition structurée ({selectedDraft.analysis.proposed_missions?.length ?? 0}{" "}
                    mission(s))
                  </h3>
                  {(selectedDraft.analysis.proposed_missions ?? []).map((m) => (
                    <div
                      key={m.ref_index}
                      className="space-y-2.5 rounded-xl border border-nexora-border bg-nexora-bg/60 p-4 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-semibold text-white">
                          #{m.ref_index + 1} · {m.title}
                        </p>
                        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
                          <span className="rounded-full border border-nexora-border px-2 py-0.5 text-nexora-cyan">
                            {m.department_slug} → {m.assigned_agent_slug}
                          </span>
                          {m.complexity ? (
                            <span className="rounded-full border border-nexora-border px-2 py-0.5 text-nexora-muted">
                              {COMPLEXITY_LABEL[m.complexity] ?? m.complexity} (
                              {m.estimated_effort ?? "standard"})
                            </span>
                          ) : null}
                          {m.requires_ceo_approval ? (
                            <span className="rounded-full border border-nexora-amber/60 bg-nexora-amber/10 px-2 py-0.5 text-nexora-amber">
                              Validation CEO requise
                            </span>
                          ) : null}
                        </div>
                      </div>
                      <p className="text-nexora-text">{m.objective}</p>
                      {m.description && m.description !== m.objective ? (
                        <p className="text-[11px] text-nexora-muted">{m.description}</p>
                      ) : null}
                      {m.expected_deliverables.length > 0 || m.acceptance_criteria.length > 0 ? (
                        <div className="grid gap-2 text-[11px] sm:grid-cols-2">
                          {m.expected_deliverables.length > 0 ? (
                            <div className="rounded-lg border border-nexora-border/60 p-2">
                              <span className="font-mono text-[10px] uppercase text-nexora-emerald">
                                Livrables attendus :
                              </span>
                              <ul className="mt-1 list-disc pl-4 text-nexora-muted">
                                {m.expected_deliverables.map((deliv, di) => (
                                  <li key={di}>{deliv}</li>
                                ))}
                              </ul>
                            </div>
                          ) : null}
                          {m.acceptance_criteria.length > 0 ? (
                            <div className="rounded-lg border border-nexora-border/60 p-2">
                              <span className="font-mono text-[10px] uppercase text-nexora-cyan">
                                Critères d&apos;acceptation :
                              </span>
                              <ul className="mt-1 list-disc pl-4 text-nexora-muted">
                                {m.acceptance_criteria.map((crit, ci) => (
                                  <li key={ci}>{crit}</li>
                                ))}
                              </ul>
                            </div>
                          ) : null}
                        </div>
                      ) : null}
                      {(m.selected_skills?.length ?? 0) > 0 ? (
                        <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                          {m.selected_skills?.map((ms) => (
                            <span
                              key={`${m.ref_index}-${ms.skill_id}`}
                              className="rounded-md border border-nexora-emerald/40 bg-nexora-emerald/10 px-2 py-0.5 text-nexora-emerald"
                            >
                              {ms.slug} ({ms.score_total}/100)
                            </span>
                          ))}
                        </div>
                      ) : null}
                      {m.depends_on_indices.length > 0 ? (
                        <p className="flex items-center gap-1 font-mono text-[11px] text-nexora-amber">
                          <GitBranch className="h-3.5 w-3.5" />
                          Dépend de :{" "}
                          {m.depends_on_indices.map((d) => `Mission #${d + 1}`).join(", ")}
                        </p>
                      ) : null}
                      {m.subtasks.length > 0 ? (
                        <div className="ml-3 space-y-1.5 border-l border-nexora-border pl-3">
                          {m.subtasks.map((sub) => (
                            <div
                              key={sub.ref_index}
                              className="space-y-0.5 text-[11px] text-nexora-muted"
                            >
                              <p>
                                • <span className="font-medium text-white">{sub.title}</span>{" "}
                                <span className="font-mono text-[10px] text-nexora-cyan">
                                  ({sub.department_slug} → {sub.assigned_agent_slug})
                                </span>{" "}
                                — {sub.objective}
                              </p>
                              {sub.depends_on_indices.length > 0 ||
                              (sub.depends_on_mission_indices?.length ?? 0) > 0 ? (
                                <p className="pl-3 font-mono text-[10px] text-nexora-amber">
                                  ←{" "}
                                  {[
                                    ...sub.depends_on_indices.map((d) => `sous-tâche #${d + 1}`),
                                    ...(sub.depends_on_mission_indices ?? []).map(
                                      (d) => `mission #${d + 1}`,
                                    ),
                                  ].join(", ")}
                                </p>
                              ) : null}
                              {(sub.selected_skills?.length ?? 0) > 0 ? (
                                <p className="pl-3 font-mono text-[10px] text-nexora-emerald">
                                  Compétences : {sub.selected_skills?.map((s) => s.slug).join(", ")}
                                </p>
                              ) : null}
                            </div>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  ))}
                </div>

                {/* Actions CEO */}
                <div className="space-y-3 border-t border-nexora-border pt-4">
                  <label
                    htmlFor="awa-decision-reason"
                    className="block font-mono text-[11px] uppercase text-nexora-muted"
                  >
                    Motif de décision CEO (obligatoire pour un refus)
                  </label>
                  <input
                    id="awa-decision-reason"
                    type="text"
                    aria-label="Motif de décision CEO"
                    value={decisionReason}
                    onChange={(e) => setDecisionReason(e.target.value)}
                    placeholder="Saisissez votre justification (ex : alignement validé, ou raison précise du refus)..."
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />

                  {selectedDraft.status === "PENDING_CEO_APPROVAL" ? (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={decisionBusy}
                        onClick={() => requestDecision(selectedDraft.id, "approve")}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-emerald/60 bg-nexora-emerald/15 px-4 py-2 font-mono text-xs font-medium text-nexora-emerald hover:bg-nexora-emerald/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        Approuver le brouillon (CEO)
                      </button>
                      <button
                        type="button"
                        disabled={decisionBusy}
                        onClick={() => requestDecision(selectedDraft.id, "reject")}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-pink/60 bg-nexora-pink/15 px-4 py-2 font-mono text-xs font-medium text-nexora-pink hover:bg-nexora-pink/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        <XCircle className="h-4 w-4" />
                        Refuser le brouillon (CEO)
                      </button>
                    </div>
                  ) : selectedDraft.status === "NEEDS_CLARIFICATION" ? (
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="font-mono text-xs text-nexora-amber">
                        Soumettez une demande clarifiée ou répondez dans le dialogue pour générer un plan approuvable.
                      </span>
                      <button
                        type="button"
                        disabled={decisionBusy}
                        onClick={() => requestDecision(selectedDraft.id, "reject")}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-pink/60 bg-nexora-pink/15 px-3 py-1.5 font-mono text-xs text-nexora-pink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Classer / Refuser
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-1 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs">
                      <p className="font-mono text-nexora-muted">
                        Décision enregistrée (
                        {DRAFT_STATUS_LABEL[selectedDraft.status] ?? selectedDraft.status}) :{" "}
                        {selectedDraft.review_reason || "—"}
                      </p>
                      {selectedDraft.created_mission_ids.length > 0 ? (
                        <p className="font-mono text-nexora-emerald">
                          {selectedDraft.created_mission_ids.length} mission(s) créée(s) sans exécution automatique.{" "}
                          <Link
                            href="/missions"
                            className="text-nexora-cyan underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          >
                            Voir les missions →
                          </Link>
                        </p>
                      ) : null}
                    </div>
                  )}

                  {lastApprovedResult ? (
                    <div className="space-y-1 rounded-xl border border-nexora-emerald/40 bg-nexora-emerald/5 p-3 text-xs">
                      <p className="font-mono text-nexora-emerald">
                        Missions créées (aucune exécution automatique lancée) :
                      </p>
                      <div className="flex flex-wrap gap-2 pt-1">
                        {lastApprovedResult.created_missions.map((m) => (
                          <Link
                            key={m.id}
                            href={`/missions/${m.id}`}
                            className="rounded-lg border border-nexora-cyan/40 px-2.5 py-1 font-mono text-[11px] text-nexora-cyan hover:bg-nexora-cyan/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          >
                            {m.title}
                          </Link>
                        ))}
                      </div>
                    </div>
                  ) : null}
                </div>
              </div>
            )}
          </section>
        </div>
      </div>

      <ConfirmDialog
        open={pendingDecision !== null}
        title={
          pendingDecision?.action === "approve"
            ? "Approuver ce brouillon de mission (CEO)"
            : "Refuser ce brouillon de mission (CEO)"
        }
        description={
          pendingDecision?.action === "approve"
            ? `Les missions et sous-tâches seront créées avec projection des compétences approuvées, sans exécution automatique. Motif : "${decisionReason.trim() || "Plan validé par le CEO."}".`
            : `Le brouillon sera marqué refusé et aucune mission ne sera créée. Motif : "${decisionReason.trim()}".`
        }
        confirmLabel={
          pendingDecision?.action === "approve"
            ? "Confirmer l'approbation CEO"
            : "Confirmer le refus CEO"
        }
        destructive={pendingDecision?.action === "reject"}
        busy={decisionBusy}
        onConfirm={() => void executeDecision()}
        onCancel={() => setPendingDecision(null)}
      />
    </AppShell>
  );
}
