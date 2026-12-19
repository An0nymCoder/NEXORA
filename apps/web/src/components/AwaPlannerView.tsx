"use client";

import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  GitBranch,
  Layers,
  Lock,
  RefreshCw,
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
  AwaDraftApproveResponse,
  AwaDraftListResponse,
  AwaPlanDraftDetail,
  EventEnvelope,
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

const COMPLEXITY_BADGE: Record<string, string> = {
  low: "border-nexora-emerald/40 text-nexora-emerald",
  medium: "border-nexora-cyan/40 text-nexora-cyan",
  high: "border-nexora-amber/50 text-nexora-amber",
  critical: "border-nexora-pink/60 text-nexora-pink",
};

export function AwaPlannerView({ userEmail }: AwaPlannerViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;

  const [draftsData, setDraftsData] = useState<AwaDraftListResponse | null>(null);
  const [selectedDraftId, setSelectedDraftId] = useState<string | null>(null);
  const [selectedDraft, setSelectedDraft] = useState<AwaPlanDraftDetail | null>(null);

  const [titleInput, setTitleInput] = useState("");
  const [requestInput, setRequestInput] = useState("");
  const [contextInput, setContextInput] = useState("");
  const [decisionReason, setDecisionReason] = useState("Plan structuré vérifié et validé par le CEO.");
  const [statusFilter, setStatusFilter] = useState("");

  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [pendingDecision, setPendingDecision] = useState<{
    draftId: string;
    action: "approve" | "reject";
  } | null>(null);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [lastApprovedResult, setLastApprovedResult] = useState<AwaDraftApproveResponse | null>(null);

  const loadDrafts = useCallback(async () => {
    setLoading(true);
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
          return updated ?? res.items[0] ?? null;
        }
        return res.items[0] ?? null;
      });
      setSelectedDraftId((prev) => prev ?? (res.items[0]?.id ?? null));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Impossible de charger les brouillons Awa.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadDrafts();
  }, [loadDrafts]);

  useEffect(() => {
    if (!draftsData || !selectedDraftId) return;
    const match = draftsData.items.find((d) => d.id === selectedDraftId);
    if (match) setSelectedDraft(match);
  }, [draftsData, selectedDraftId]);

  const handleSseEvent = useCallback(
    (event: EventEnvelope) => {
      if (event.type.startsWith("awa.")) {
        void loadDrafts();
      }
    },
    [loadDrafts],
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
      await loadDrafts();
      setNotice(
        created.status === "NEEDS_CLARIFICATION"
          ? "Awa signale une demande ambiguë ou incomplète et demande des précisions."
          : `Brouillon structuré généré (${created.analysis.proposed_missions?.length ?? 0} mission(s)). En attente de décision CEO.`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Échec de l'analyse d'Awa.");
    } finally {
      setAnalyzing(false);
    }
  }

  async function executeDecision() {
    if (!pendingDecision) return;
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
              reason: decisionReason.trim() || "Validation CEO.",
              project_skills_to_workspaces: true,
            },
          },
        );
        setSelectedDraft(res.draft);
        setLastApprovedResult(res);
        setNotice(
          `Brouillon approuvé : ${res.created_missions.length} mission(s) créée(s) sans exécution automatique (${res.projected_skills_count} skill(s) APPROVED projeté(s)).`,
        );
      } else {
        const rejected = await apiRequest<AwaPlanDraftDetail>(
          `/api/awa/drafts/${pendingDecision.draftId}/reject`,
          {
            method: "POST",
            body: {
              reason: decisionReason.trim() || "Refus CEO.",
            },
          },
        );
        setSelectedDraft(rejected);
        setLastApprovedResult(null);
        setNotice("Brouillon refusé par le CEO. Aucune mission créée.");
      }
      await loadDrafts();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Décision CEO refusée par le backend.");
    } finally {
      setPendingDecision(null);
      setDecisionBusy(false);
    }
  }

  const counts = draftsData?.counts_by_status ?? {};

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Phase 4.3 · Intelligence de Planification d&apos;Awa
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <Sparkles className="h-5 w-5 text-nexora-cyan" />
              Planification &amp; Brouillons de Missions
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Awa décompose vos demandes en objectifs, contraintes, tâches, dépendances, complexité et sélectionne uniquement les skills APPROVED.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-3 py-1 font-mono text-[11px] text-nexora-emerald">
              <Lock className="h-3 w-3" />
              toolPermission=strict · Exécution auto désactivée
            </span>
            <Link
              href="/awa"
              className="rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-nexora-muted hover:border-nexora-cyan/50 hover:text-white"
            >
              Conversations Awa →
            </Link>
          </div>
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
              label: "Clarification requise",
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

        {error ? (
          <div role="alert" className="flex items-start gap-2 rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {notice ? (
          <div role="status" className="flex items-center gap-2 rounded-2xl border border-nexora-emerald/50 bg-nexora-emerald/10 p-4 text-sm text-nexora-emerald">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{notice}</span>
          </div>
        ) : null}

        <div className="grid gap-6 lg:grid-cols-12">
          {/* Colonne gauche : soumission + liste des brouillons */}
          <aside className="space-y-4 lg:col-span-5">
            <form onSubmit={handleAnalyzeSubmit} className="nexora-panel rounded-2xl p-4 space-y-3">
              <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                <Bot className="h-4 w-4" />
                Soumettre une demande à Awa
              </h2>
              <input
                type="text"
                aria-label="Titre du brouillon"
                value={titleInput}
                onChange={(e) => setTitleInput(e.target.value)}
                placeholder="Titre court (optionnel)"
                className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus:border-nexora-cyan focus:outline-none"
              />
              <textarea
                aria-label="Demande CEO en langage naturel"
                rows={4}
                value={requestInput}
                onChange={(e) => setRequestInput(e.target.value)}
                placeholder="Ex: Concevoir une API REST Python sécurisée avec JWT et tests, puis produire une vidéo B2B et une campagne LinkedIn."
                className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus:border-nexora-cyan focus:outline-none"
              />
              <input
                type="text"
                aria-label="Contexte additionnel"
                value={contextInput}
                onChange={(e) => setContextInput(e.target.value)}
                placeholder="Contraintes ou contexte complémentaire (optionnel)"
                className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white focus:border-nexora-cyan focus:outline-none"
              />
              <button
                type="submit"
                disabled={analyzing}
                className="w-full rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50"
              >
                {analyzing ? "Analyse en cours..." : "Analyser et générer un brouillon"}
              </button>
            </form>

            <section className="nexora-panel rounded-2xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  Brouillons persistés ({draftsData?.items.length ?? 0})
                </h2>
                <div className="flex items-center gap-2">
                  <select
                    aria-label="Filtrer les brouillons par statut"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    className="rounded-lg border border-nexora-border bg-nexora-bg px-2 py-1 text-[11px] text-white"
                  >
                    <option value="">Tous statuts</option>
                    <option value="PENDING_CEO_APPROVAL">PENDING_CEO_APPROVAL</option>
                    <option value="NEEDS_CLARIFICATION">NEEDS_CLARIFICATION</option>
                    <option value="APPROVED">APPROVED</option>
                    <option value="REJECTED">REJECTED</option>
                  </select>
                  <button
                    type="button"
                    onClick={() => void loadDrafts()}
                    className="rounded-lg border border-nexora-border p-1.5 text-nexora-muted hover:text-white"
                    aria-label="Actualiser les brouillons"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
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
                <div className="max-h-[480px] space-y-2 overflow-y-auto pr-1">
                  {draftsData.items.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setSelectedDraftId(item.id);
                        setSelectedDraft(item);
                        setLastApprovedResult(null);
                      }}
                      className={`w-full rounded-xl border p-3 text-left transition ${
                        selectedDraft?.id === item.id
                          ? "border-nexora-cyan bg-nexora-panelSoft"
                          : "border-nexora-border bg-nexora-bg/60 hover:border-nexora-violet/50"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-xs font-semibold text-white line-clamp-1">
                          {item.title}
                        </span>
                        <span
                          className={`shrink-0 rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                            DRAFT_STATUS_BADGE[item.status] ?? ""
                          }`}
                        >
                          {item.status}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-[11px] text-nexora-muted">
                        {item.ceo_request}
                      </p>
                      <div className="mt-2 flex flex-wrap gap-2 font-mono text-[10px] text-nexora-muted">
                        <span>Complexité : {item.overall_complexity}</span>
                        <span>· {item.analysis.proposed_missions?.length ?? 0} mission(s)</span>
                        <span>· {item.selected_approved_skills.length} skill(s)</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </section>
          </aside>

          {/* Colonne droite : détail du plan et validation CEO */}
          <section className="space-y-4 lg:col-span-7">
            {!selectedDraft ? (
              <div className="nexora-panel rounded-2xl p-10 text-center text-sm text-nexora-muted">
                Sélectionnez un brouillon ou soumettez une demande pour inspecter le plan structuré d&apos;Awa.
              </div>
            ) : (
              <div className="nexora-panel rounded-2xl p-5 space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-nexora-border pb-4">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${
                          DRAFT_STATUS_BADGE[selectedDraft.status] ?? ""
                        }`}
                      >
                        {selectedDraft.status}
                      </span>
                      <span
                        className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${
                          COMPLEXITY_BADGE[selectedDraft.overall_complexity] ?? ""
                        }`}
                      >
                        Complexité : {selectedDraft.overall_complexity}
                      </span>
                      <span className="rounded-full border border-nexora-border px-2.5 py-0.5 font-mono text-[11px] text-nexora-muted">
                        Mode : {selectedDraft.planner_mode} · Confiance {Math.round(selectedDraft.confidence_score * 100)}%
                      </span>
                    </div>
                    <h2 className="mt-2 text-lg font-semibold text-white">{selectedDraft.title}</h2>
                    <p className="mt-1 text-xs text-nexora-muted">{selectedDraft.ceo_request}</p>
                  </div>
                </div>

                {/* Clarification si demande ambiguë / incomplète */}
                {selectedDraft.status === "NEEDS_CLARIFICATION" ? (
                  <div className="rounded-xl border border-nexora-amber/50 bg-nexora-amber/10 p-4 space-y-2 text-xs">
                    <p className="font-mono font-semibold text-nexora-amber">
                      Évaluation : {selectedDraft.request_assessment} — Clarification requise avant planification
                    </p>
                    {selectedDraft.missing_information.length > 0 ? (
                      <ul className="list-disc pl-5 text-nexora-text space-y-1">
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
                        <ul className="mt-1 list-disc pl-5 text-white space-y-1">
                          {selectedDraft.clarification_questions.map((q, i) => (
                            <li key={i}>{q}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {/* Objectifs, contraintes, livrables */}
                <div className="grid gap-3 md:grid-cols-3 text-xs">
                  <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 space-y-1.5">
                    <p className="font-mono text-[11px] uppercase text-nexora-cyan">Objectifs</p>
                    {selectedDraft.objectives.length === 0 ? (
                      <p className="text-nexora-muted">Non extraits</p>
                    ) : (
                      <ul className="list-disc pl-4 space-y-1 text-nexora-text">
                        {selectedDraft.objectives.map((obj, idx) => (
                          <li key={idx}>{obj}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 space-y-1.5">
                    <p className="font-mono text-[11px] uppercase text-nexora-amber">Contraintes</p>
                    {selectedDraft.constraints.length === 0 ? (
                      <p className="text-nexora-muted">Aucune contrainte explicite</p>
                    ) : (
                      <ul className="list-disc pl-4 space-y-1 text-nexora-text">
                        {selectedDraft.constraints.map((c, idx) => (
                          <li key={idx}>{c}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 space-y-1.5">
                    <p className="font-mono text-[11px] uppercase text-nexora-emerald">Livrables</p>
                    {selectedDraft.deliverables.length === 0 ? (
                      <p className="text-nexora-muted">En attente</p>
                    ) : (
                      <ul className="list-disc pl-4 space-y-1 text-nexora-text">
                        {selectedDraft.deliverables.map((d, idx) => (
                          <li key={idx}>{d}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                {/* Compétences & Skills APPROVED */}
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-4 space-y-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 font-mono uppercase text-nexora-emerald">
                      <ShieldCheck className="h-4 w-4" />
                      Skills APPROVED sélectionnés ({selectedDraft.selected_approved_skills.length})
                    </span>
                    <span className="font-mono text-[11px] text-nexora-muted">
                      Compétences : {selectedDraft.required_competencies.join(", ") || "générales"}
                    </span>
                  </div>

                  {selectedDraft.selected_approved_skills.length > 0 ? (
                    <div className="grid gap-2 sm:grid-cols-2">
                      {selectedDraft.selected_approved_skills.map((sk) => (
                        <div
                          key={sk.skill_id}
                          className="rounded-lg border border-nexora-emerald/40 bg-nexora-emerald/5 p-2.5"
                        >
                          <div className="flex items-center justify-between font-mono text-[11px]">
                            <span className="font-semibold text-white">{sk.slug}</span>
                            <span className="text-nexora-emerald">{sk.score_total}/100</span>
                          </div>
                          <p className="mt-1 text-[11px] text-nexora-muted">{sk.selection_reason}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}

                  {selectedDraft.skill_gaps.length > 0 ? (
                    <div className="rounded-lg border border-nexora-amber/40 bg-nexora-amber/10 p-2.5 text-[11px] text-nexora-amber">
                      {selectedDraft.skill_gaps.map((g, i) => (
                        <p key={i}>⚠ {g}</p>
                      ))}
                    </div>
                  ) : null}
                </div>

                {/* Décomposition en missions, sous-tâches et dépendances */}
                <div className="space-y-3">
                  <h3 className="flex items-center gap-1.5 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                    <Layers className="h-4 w-4" />
                    Décomposition structurée ({selectedDraft.analysis.proposed_missions?.length ?? 0} mission(s))
                  </h3>
                  {(selectedDraft.analysis.proposed_missions ?? []).map((m) => (
                    <div
                      key={m.ref_index}
                      className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-4 text-xs space-y-2"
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
                              {m.complexity} ({m.estimated_effort ?? "standard"})
                            </span>
                          ) : null}
                        </div>
                      </div>
                      <p className="text-nexora-text">{m.objective}</p>
                      {m.depends_on_indices.length > 0 ? (
                        <p className="flex items-center gap-1 font-mono text-[11px] text-nexora-amber">
                          <GitBranch className="h-3.5 w-3.5" />
                          Dépend de :{" "}
                          {m.depends_on_indices.map((d) => `Mission #${d + 1}`).join(", ")}
                        </p>
                      ) : null}
                      {m.subtasks.length > 0 ? (
                        <div className="ml-3 border-l border-nexora-border pl-3 space-y-1">
                          {m.subtasks.map((sub) => (
                            <p key={sub.ref_index} className="text-[11px] text-nexora-muted">
                              • <span className="text-white">{sub.title}</span> — {sub.objective}
                            </p>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  ))}
                </div>

                {/* Actions CEO (Validation / Refus) */}
                <div className="space-y-3 border-t border-nexora-border pt-4">
                  <label className="block font-mono text-[11px] uppercase text-nexora-muted">
                    Motif de décision CEO
                  </label>
                  <input
                    type="text"
                    aria-label="Motif de décision CEO"
                    value={decisionReason}
                    onChange={(e) => setDecisionReason(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white"
                  />

                  {selectedDraft.status === "PENDING_CEO_APPROVAL" ? (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={decisionBusy}
                        onClick={() =>
                          setPendingDecision({ draftId: selectedDraft.id, action: "approve" })
                        }
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-emerald/60 bg-nexora-emerald/15 px-4 py-2 font-mono text-xs font-medium text-nexora-emerald hover:bg-nexora-emerald/25 disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        Approuver le brouillon (CEO)
                      </button>
                      <button
                        type="button"
                        disabled={decisionBusy}
                        onClick={() =>
                          setPendingDecision({ draftId: selectedDraft.id, action: "reject" })
                        }
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-pink/60 bg-nexora-pink/15 px-4 py-2 font-mono text-xs font-medium text-nexora-pink hover:bg-nexora-pink/25 disabled:opacity-50"
                      >
                        <XCircle className="h-4 w-4" />
                        Refuser le brouillon (CEO)
                      </button>
                    </div>
                  ) : selectedDraft.status === "NEEDS_CLARIFICATION" ? (
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="font-mono text-xs text-nexora-amber">
                        Soumettez une demande clarifiée pour pouvoir générer un plan approuvable.
                      </span>
                      <button
                        type="button"
                        disabled={decisionBusy}
                        onClick={() =>
                          setPendingDecision({ draftId: selectedDraft.id, action: "reject" })
                        }
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-pink/60 bg-nexora-pink/15 px-3 py-1.5 font-mono text-xs text-nexora-pink"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Classer / Refuser
                      </button>
                    </div>
                  ) : (
                    <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs space-y-1">
                      <p className="font-mono text-nexora-muted">
                        Décision enregistrée ({selectedDraft.status}) : {selectedDraft.review_reason}
                      </p>
                      {selectedDraft.created_mission_ids.length > 0 ? (
                        <p className="font-mono text-nexora-emerald">
                          {selectedDraft.created_mission_ids.length} mission(s) persistée(s) sans exécution automatique.{" "}
                          <Link href="/missions" className="underline text-nexora-cyan">
                            Voir les missions →
                          </Link>
                        </p>
                      ) : null}
                    </div>
                  )}

                  {lastApprovedResult ? (
                    <div className="rounded-xl border border-nexora-emerald/40 bg-nexora-emerald/5 p-3 text-xs space-y-1">
                      <p className="font-mono text-nexora-emerald">
                        Missions créées (statut initial planifié, aucune exécution runtime lancée) :
                      </p>
                      <div className="flex flex-wrap gap-2 pt-1">
                        {lastApprovedResult.created_missions.map((m) => (
                          <Link
                            key={m.id}
                            href={`/missions/${m.id}`}
                            className="rounded-lg border border-nexora-cyan/40 px-2.5 py-1 font-mono text-[11px] text-nexora-cyan hover:bg-nexora-cyan/10"
                          >
                            {m.title} ({m.status})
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
            ? `Les missions et sous-tâches seront créées en PostgreSQL avec projection des skills APPROVED, sans aucune exécution automatique. Motif : "${decisionReason}".`
            : `Le brouillon sera marqué REJECTED et aucune mission ne sera créée. Motif : "${decisionReason}".`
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
