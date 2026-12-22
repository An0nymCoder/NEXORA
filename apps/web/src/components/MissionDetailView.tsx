"use client";

import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  FileCheck2,
  GitBranch,
  History,
  Lock,
  Play,
  Send,
  ShieldAlert,
  ShieldCheck,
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
  EventEnvelope,
  MissionDetailResponse,
  MissionSkillSelectionItem,
  MissionStatus,
  RuntimeStatusResponse,
  SkillListResponse,
  SkillSummary,
} from "@/lib/types";

interface MissionDetailViewProps {
  missionId: string;
  userEmail: string;
}

interface MissionDeliverable {
  id: string;
  title: string;
  deliverable_type: string;
  content_summary: string;
  resource_uri: string | null;
  sha256_digest: string | null;
  validation_status: string;
  created_at: string;
}

interface ExecutionApprovalResponse {
  mission_id: string;
  plan_version: number;
  plan_checksum: string;
  execution_readiness: string;
  valid: boolean;
  reasons: string[];
}

interface ExecutionPrepareResult {
  mission_id: string;
  execution_readiness: string;
  runtime_enabled: boolean;
  wave_count: number;
  prepared_session_ids: string[];
  blocked_missions: string[];
}

const NEXT_STATUS_OPTIONS: Record<string, MissionStatus[]> = {
  draft: ["planned", "awaiting_approval", "cancelled"],
  planned: ["awaiting_approval", "queued", "cancelled"],
  awaiting_approval: ["queued", "blocked", "cancelled"],
  queued: ["running", "blocked", "cancelled"],
  running: ["review", "blocked", "failed", "cancelled"],
  blocked: ["queued", "running", "cancelled"],
  review: ["completed", "running", "failed", "cancelled"],
  failed: ["queued", "cancelled"],
  completed: ["review", "queued"],
  cancelled: [],
};

const STATUS_LABELS: Record<string, string> = {
  draft: "Brouillon",
  planned: "Planifiée",
  awaiting_approval: "En attente CEO",
  queued: "En file",
  running: "En cours",
  blocked: "Bloquée",
  review: "En revue",
  completed: "Terminée",
  failed: "Échouée",
  cancelled: "Annulée",
};

const PRIORITY_LABELS: Record<string, string> = {
  low: "Basse",
  normal: "Normale",
  high: "Haute",
  urgent: "Urgente",
};

const LOG_TYPE_LABELS: Record<string, string> = {
  progress: "Avancement",
  comment: "Commentaire",
  report: "Rapport",
  error: "Erreur",
  status_changed: "Changement de statut",
  delegated: "Délégation",
  created: "Création",
};

const VALIDATION_LABELS: Record<string, string> = {
  pending: "En attente",
  validated: "Validé",
  rejected: "Rejeté",
};

const DELIVERABLE_TYPE_LABELS: Record<string, string> = {
  file: "Fichier",
  report: "Rapport",
  analysis: "Analyse",
  document: "Document",
  structured_result: "Résultat structuré",
  resource_ref: "Référence",
};

export function MissionDetailView({ missionId, userEmail }: MissionDetailViewProps) {
  const router = useRouter();
  const [detail, setDetail] = useState<MissionDetailResponse | null>(null);
  const [targetStatus, setTargetStatus] = useState<MissionStatus>("queued");
  const [transitionNote, setTransitionNote] = useState("");
  const [execSummary, setExecSummary] = useState("");
  const [ceoApproved, setCeoApproved] = useState(false);

  const [logMessage, setLogMessage] = useState("");
  const [logType, setLogType] = useState<"progress" | "comment" | "report" | "error">("progress");
  const [delLabel, setDelLabel] = useState("");
  const [delLoc, setDelLoc] = useState("");
  const [missionSkills, setMissionSkills] = useState<MissionSkillSelectionItem[]>([]);
  const [approvedCatalog, setApprovedCatalog] = useState<SkillSummary[]>([]);
  const [selectedSkillIds, setSelectedSkillIds] = useState<string[]>([]);

  const [runtimeStatus, setRuntimeStatus] = useState<RuntimeStatusResponse | null>(null);
  const [deliverables, setDeliverables] = useState<MissionDeliverable[]>([]);
  const [readinessState, setReadinessState] = useState<string | null>(null);
  const [newDelTitle, setNewDelTitle] = useState("");
  const [newDelType, setNewDelType] = useState<
    "file" | "report" | "analysis" | "document" | "structured_result" | "resource_ref"
  >("report");
  const [newDelSummary, setNewDelSummary] = useState("");
  const [newDelUri, setNewDelUri] = useState("");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmCancelPrepOpen, setConfirmCancelPrepOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const syncFormWithMission = useCallback((mission: MissionDetailResponse["mission"]) => {
    const options = NEXT_STATUS_OPTIONS[mission.status] ?? [];
    if (options.length > 0) {
      setTargetStatus(options[0]);
    }
    setCeoApproved(false);
    setExecSummary(mission.execution_summary ?? "");
  }, []);

  const handleApiError = useCallback(
    (err: unknown, fallback: string) => {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : fallback);
    },
    [router],
  );

  const loadDetail = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const res = await apiRequest<MissionDetailResponse>(`/api/missions/${missionId}`);
        setDetail(res);
        syncFormWithMission(res.mission);

        const [projSkills, skillsCat, delivList, rtStatus] = await Promise.all([
          apiRequest<MissionSkillSelectionItem[]>(`/api/skills/missions/${missionId}`).catch(
            () => [],
          ),
          apiRequest<SkillListResponse>("/api/skills?status=APPROVED").catch(() => null),
          apiRequest<MissionDeliverable[]>(
            `/api/execution/missions/${missionId}/deliverables`,
          ).catch(() => []),
          apiRequest<RuntimeStatusResponse>("/api/runtime/status").catch(() => null),
        ]);
        setMissionSkills(projSkills);
        setApprovedCatalog(skillsCat?.items ?? []);
        setSelectedSkillIds(projSkills.filter((s) => s.is_active).map((s) => s.skill_id));
        setDeliverables(delivList);
        if (rtStatus) setRuntimeStatus(rtStatus);
      } catch (err) {
        handleApiError(err, "Impossible de charger la mission.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [handleApiError, missionId, syncFormWithMission],
  );

  useEffect(() => {
    void loadDetail(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadDetail]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (event.aggregate_id === missionId || event.type.startsWith("mission.")) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadDetail(true);
        }, 300);
      }
    },
    [loadDetail, missionId],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function executeTransition() {
    if (!detail) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<MissionDetailResponse>(
        `/api/missions/${missionId}/transition`,
        {
          method: "POST",
          body: {
            target_status: targetStatus,
            note: transitionNote.trim(),
            execution_summary: execSummary.trim() || null,
            ceo_approved: ceoApproved,
            reopen: detail.mission.status === "completed",
          },
        },
      );
      setDetail(updated);
      syncFormWithMission(updated.mission);
      setTransitionNote("");
      setConfirmOpen(false);
      setNotice(
        `Statut mis à jour vers « ${STATUS_LABELS[updated.mission.status] ?? updated.mission.status} ».`,
      );
    } catch (err) {
      setConfirmOpen(false);
      handleApiError(err, "Transition refusée.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAddLog(event: FormEvent) {
    event.preventDefault();
    if (!logMessage.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = {
        entry_type: logType,
        message: logMessage.trim(),
      };
      if (delLabel.trim() && delLoc.trim()) {
        body.deliverable_ref = {
          label: delLabel.trim(),
          location: delLoc.trim(),
          kind: "deliverable",
        };
      }
      const updated = await apiRequest<MissionDetailResponse>(`/api/missions/${missionId}/logs`, {
        method: "POST",
        body,
      });
      setDetail(updated);
      setLogMessage("");
      setDelLabel("");
      setDelLoc("");
      setNotice("Entrée ajoutée au journal de la mission.");
    } catch (err) {
      handleApiError(err, "Ajout impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleProjectSkills() {
    if (selectedSkillIds.length === 0) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<MissionSkillSelectionItem[]>(
        `/api/skills/missions/${missionId}`,
        {
          method: "POST",
          body: {
            skill_ids: selectedSkillIds,
            rationale: "Projection gouvernée depuis la fiche mission.",
          },
        },
      );
      setMissionSkills(updated);
      setNotice(`${updated.length} compétence(s) approuvée(s) associée(s) à la mission.`);
      await loadDetail(true);
    } catch (err) {
      handleApiError(err, "Projection des compétences refusée.");
    } finally {
      setBusy(false);
    }
  }

  async function handleExecutionAction(action: "approve" | "prepare" | "authorize") {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (action === "approve") {
        const res = await apiRequest<ExecutionApprovalResponse>(
          `/api/execution/missions/${missionId}/approve`,
          { method: "POST" },
        );
        setReadinessState(res.execution_readiness);
        setNotice(
          res.valid
            ? `Approbation CEO scellée (v${res.plan_version}, état : ${res.execution_readiness}).`
            : `Approbation enregistrée avec réserves : ${res.reasons.join(", ")}.`,
        );
      } else if (action === "prepare") {
        const res = await apiRequest<ExecutionPrepareResult>(
          `/api/execution/missions/${missionId}/prepare`,
          { method: "POST" },
        );
        setReadinessState(res.execution_readiness);
        setNotice(
          `Préparation effectuée (${res.wave_count} vague(s), ${res.prepared_session_ids.length} session(s) prête(s)).`,
        );
      } else {
        await apiRequest(`/api/execution/missions/${missionId}/authorize`, { method: "POST" });
        setNotice("Exécution réelle autorisée pour cette mission.");
      }
      await loadDetail(true);
    } catch (err) {
      handleApiError(err, "Action d'exécution refusée.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCancelPreparation() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<{ mission_id: string; execution_readiness: string }>(
        `/api/execution/missions/${missionId}/cancel-preparation`,
        { method: "POST" },
      );
      setConfirmCancelPrepOpen(false);
      setReadinessState(res.execution_readiness);
      setNotice("Préparation annulée.");
      await loadDetail(true);
    } catch (err) {
      setConfirmCancelPrepOpen(false);
      handleApiError(err, "Annulation de préparation impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateDeliverable(event: FormEvent) {
    event.preventDefault();
    if (newDelTitle.trim().length < 2) {
      setError("Veuillez saisir un titre de livrable (2 caractères min.).");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiRequest<MissionDeliverable>(`/api/execution/missions/${missionId}/deliverables`, {
        method: "POST",
        body: {
          deliverable_type: newDelType,
          title: newDelTitle.trim(),
          content_summary: newDelSummary.trim(),
          resource_uri: newDelUri.trim() || null,
        },
      });
      setNewDelTitle("");
      setNewDelSummary("");
      setNewDelUri("");
      setNotice("Livrable enregistré.");
      await loadDetail(true);
    } catch (err) {
      handleApiError(err, "Impossible d'enregistrer le livrable.");
    } finally {
      setBusy(false);
    }
  }

  async function handleValidateDeliverable(
    deliverableId: string,
    decision: "validated" | "rejected",
  ) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiRequest<MissionDeliverable>(
        `/api/execution/deliverables/${deliverableId}/validate`,
        {
          method: "POST",
          body: { decision },
        },
      );
      setNotice(decision === "validated" ? "Livrable validé par le CEO." : "Livrable rejeté.");
      await loadDetail(true);
    } catch (err) {
      handleApiError(err, "Validation du livrable refusée.");
    } finally {
      setBusy(false);
    }
  }

  const m = detail?.mission;
  const availableTransitions = m ? (NEXT_STATUS_OPTIONS[m.status] ?? []) : [];
  const runtimeLocked = runtimeStatus ? !runtimeStatus.runtime_enabled : true;

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Link
              href="/missions"
              className="inline-flex items-center gap-1.5 font-mono text-xs text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Retour aux missions
            </Link>
            <h1 className="mt-2 text-2xl font-semibold text-white">
              {m?.title ?? "Détail mission"}
            </h1>
            {m ? (
              <p className="mt-1 font-mono text-xs text-nexora-muted">
                {m.department_name} → {m.assigned_agent_name}
                {m.delegated_by_agent_slug
                  ? ` (déléguée par ${m.delegated_by_agent_slug.toUpperCase()})`
                  : ""}{" "}
                · Priorité {PRIORITY_LABELS[m.priority] ?? m.priority}
              </p>
            ) : null}
          </div>

          {m ? (
            <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
              {m.requires_ceo_approval ? (
                <span className="inline-flex items-center gap-1 rounded-full border border-nexora-amber/50 bg-nexora-amber/10 px-3 py-1 text-nexora-amber">
                  <ShieldAlert className="h-3.5 w-3.5" />
                  Validation CEO requise
                </span>
              ) : null}
              <span className="rounded-full border border-nexora-cyan/60 bg-nexora-cyan/15 px-3 py-1 text-nexora-cyan">
                Statut : {STATUS_LABELS[m.status] ?? m.status}
              </span>
            </div>
          ) : null}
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

        {loading && !detail ? (
          <div className="nexora-panel rounded-2xl p-6 font-mono text-sm text-nexora-muted">
            Chargement de la mission...
          </div>
        ) : detail && m ? (
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="space-y-6 lg:col-span-2">
              {/* Cadrage & critères */}
              <section className="nexora-panel space-y-3 rounded-2xl p-5">
                <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  Objectif &amp; Cadrage
                </h2>
                <p className="text-sm text-white">{m.objective}</p>
                {m.description && m.description !== m.objective ? (
                  <p className="text-xs text-nexora-text">{m.description}</p>
                ) : null}
                <p className="text-xs text-nexora-muted">
                  Demande CEO : {m.original_ceo_request}
                </p>
                {m.expected_result ? (
                  <p className="text-xs text-nexora-cyan">Résultat attendu : {m.expected_result}</p>
                ) : null}

                {m.execution_error ? (
                  <div
                    role="alert"
                    className="rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 p-3 text-xs text-nexora-pink"
                  >
                    <p className="font-mono font-semibold">Erreur d&apos;exécution signalée :</p>
                    <p className="mt-1">{m.execution_error}</p>
                  </div>
                ) : null}

                {(m.expected_deliverables.length > 0 || m.acceptance_criteria.length > 0) ? (
                  <div className="grid gap-3 pt-1 text-xs sm:grid-cols-2">
                    {m.expected_deliverables.length > 0 ? (
                      <div className="rounded-xl border border-nexora-border bg-nexora-bg/50 p-3">
                        <p className="font-mono text-[10px] uppercase text-nexora-emerald">
                          Livrables attendus
                        </p>
                        <ul className="mt-1.5 list-disc space-y-1 pl-4 text-nexora-text">
                          {m.expected_deliverables.map((item, idx) => (
                            <li key={idx}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                    {m.acceptance_criteria.length > 0 ? (
                      <div className="rounded-xl border border-nexora-border bg-nexora-bg/50 p-3">
                        <p className="font-mono text-[10px] uppercase text-nexora-cyan">
                          Critères d&apos;acceptation
                        </p>
                        <ul className="mt-1.5 list-disc space-y-1 pl-4 text-nexora-text">
                          {m.acceptance_criteria.map((item, idx) => (
                            <li key={idx}>{item}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {m.deliverable_refs.length > 0 ? (
                  <div className="pt-2">
                    <p className="font-mono text-[11px] uppercase text-nexora-muted">
                      Références livrables
                    </p>
                    <ul className="mt-1 space-y-1 font-mono text-xs text-nexora-emerald">
                      {m.deliverable_refs.map((ref, idx) => (
                        <li key={idx}>
                          {ref.label} → {ref.location}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </section>

              {/* Exécution & Livrables */}
              <section className="nexora-panel space-y-4 rounded-2xl p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                    <FileCheck2 className="h-4 w-4" />
                    Exécution &amp; Livrables
                  </h2>
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10px] ${
                      runtimeLocked
                        ? "border-nexora-amber/40 bg-nexora-amber/10 text-nexora-amber"
                        : "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald"
                    }`}
                  >
                    <Lock className="h-3 w-3" />
                    {runtimeLocked ? "Exécution réelle verrouillée" : "Moteur actif"}
                  </span>
                </div>

                {readinessState ? (
                  <p className="font-mono text-[11px] text-nexora-muted">
                    État de préparation : <strong className="text-white">{readinessState}</strong>
                  </p>
                ) : null}

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleExecutionAction("approve")}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-emerald/60 bg-nexora-emerald/15 px-3 py-1.5 font-mono text-xs text-nexora-emerald hover:bg-nexora-emerald/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Sceller l&apos;approbation
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleExecutionAction("prepare")}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    <Play className="h-3.5 w-3.5" />
                    Préparer l&apos;exécution
                  </button>
                  <button
                    type="button"
                    disabled={busy || runtimeLocked}
                    title={
                      runtimeLocked
                        ? "L'exécution réelle est verrouillée par la politique de sécurité."
                        : "Autoriser le lancement de l'exécution"
                    }
                    onClick={() => void handleExecutionAction("authorize")}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-violet/60 bg-nexora-violet/15 px-3 py-1.5 font-mono text-xs text-nexora-violet hover:bg-nexora-violet/25 disabled:opacity-45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    Autoriser l&apos;exécution
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setConfirmCancelPrepOpen(true)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-3 py-1.5 font-mono text-xs text-nexora-pink hover:bg-nexora-pink/20 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    Annuler la préparation
                  </button>
                </div>

                {/* Liste des livrables */}
                <div className="space-y-2 border-t border-nexora-border pt-3">
                  <p className="font-mono text-[11px] uppercase text-nexora-muted">
                    Livrables enregistrés ({deliverables.length})
                  </p>
                  {deliverables.length === 0 ? (
                    <p className="text-xs text-nexora-muted">
                      Aucun livrable enregistré pour cette mission.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {deliverables.map((del) => (
                        <div
                          key={del.id}
                          className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <span className="font-semibold text-white">{del.title}</span>
                              <span className="ml-2 font-mono text-[10px] text-nexora-muted">
                                {DELIVERABLE_TYPE_LABELS[del.deliverable_type] ??
                                  del.deliverable_type}
                              </span>
                            </div>
                            <span className="rounded-full border border-nexora-border px-2 py-0.5 font-mono text-[10px] text-nexora-cyan">
                              {VALIDATION_LABELS[del.validation_status] ?? del.validation_status}
                            </span>
                          </div>
                          {del.content_summary ? (
                            <p className="mt-1 text-nexora-muted">{del.content_summary}</p>
                          ) : null}
                          {del.resource_uri ? (
                            <p className="mt-1 truncate font-mono text-[10px] text-nexora-cyan">
                              {del.resource_uri}
                            </p>
                          ) : null}
                          {del.validation_status !== "validated" &&
                          del.validation_status !== "rejected" ? (
                            <div className="mt-2 flex gap-2">
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void handleValidateDeliverable(del.id, "validated")}
                                className="inline-flex items-center gap-1 rounded-lg border border-nexora-emerald/50 px-2.5 py-1 font-mono text-[10px] text-nexora-emerald hover:bg-nexora-emerald/15 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                              >
                                <CheckCircle2 className="h-3 w-3" /> Valider
                              </button>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => void handleValidateDeliverable(del.id, "rejected")}
                                className="inline-flex items-center gap-1 rounded-lg border border-nexora-pink/50 px-2.5 py-1 font-mono text-[10px] text-nexora-pink hover:bg-nexora-pink/15 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                              >
                                <XCircle className="h-3 w-3" /> Rejeter
                              </button>
                            </div>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Ajout livrable */}
                  <form
                    onSubmit={handleCreateDeliverable}
                    className="grid gap-2 rounded-xl border border-nexora-border/70 bg-nexora-bg/40 p-3 sm:grid-cols-2"
                  >
                    <input
                      aria-label="Titre du livrable"
                      placeholder="Titre du livrable"
                      value={newDelTitle}
                      onChange={(e) => setNewDelTitle(e.target.value)}
                      className="rounded-lg border border-nexora-border bg-[#0d0e1f] px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    />
                    <select
                      aria-label="Type de livrable"
                      value={newDelType}
                      onChange={(e) =>
                        setNewDelType(
                          e.target.value as
                            | "file"
                            | "report"
                            | "analysis"
                            | "document"
                            | "structured_result"
                            | "resource_ref",
                        )
                      }
                      className="rounded-lg border border-nexora-border bg-[#0d0e1f] px-2.5 py-1.5 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      {Object.entries(DELIVERABLE_TYPE_LABELS).map(([val, label]) => (
                        <option key={val} value={val}>
                          {label}
                        </option>
                      ))}
                    </select>
                    <input
                      aria-label="Résumé du livrable"
                      placeholder="Synthèse du livrable (optionnelle)"
                      value={newDelSummary}
                      onChange={(e) => setNewDelSummary(e.target.value)}
                      className="rounded-lg border border-nexora-border bg-[#0d0e1f] px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    />
                    <div className="flex gap-2">
                      <input
                        aria-label="Lien ou référence du livrable"
                        placeholder="Lien / référence (optionnel)"
                        value={newDelUri}
                        onChange={(e) => setNewDelUri(e.target.value)}
                        className="flex-1 rounded-lg border border-nexora-border bg-[#0d0e1f] px-2.5 py-1.5 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      />
                      <button
                        type="submit"
                        disabled={busy}
                        className="shrink-0 rounded-lg border border-nexora-cyan/50 bg-nexora-cyan/15 px-3 py-1.5 font-mono text-xs text-nexora-cyan disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        Ajouter
                      </button>
                    </div>
                  </form>
                </div>
              </section>

              {/* Transitions de statut */}
              {availableTransitions.length > 0 ? (
                <section className="nexora-panel space-y-4 rounded-2xl p-5">
                  <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                    Faire évoluer le statut
                  </h2>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <select
                      aria-label="Statut cible"
                      value={targetStatus}
                      onChange={(e) => setTargetStatus(e.target.value as MissionStatus)}
                      className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      {availableTransitions.map((st) => (
                        <option key={st} value={st}>
                          {STATUS_LABELS[st] ?? st}
                        </option>
                      ))}
                    </select>
                    <input
                      aria-label="Note de transition"
                      placeholder="Note justificative..."
                      value={transitionNote}
                      onChange={(e) => setTransitionNote(e.target.value)}
                      className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    />
                  </div>
                  <textarea
                    aria-label="Résumé d'exécution"
                    rows={2}
                    placeholder="Résumé d'avancement (optionnel)..."
                    value={execSummary}
                    onChange={(e) => setExecSummary(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                  {m.status === "awaiting_approval" ? (
                    <label className="flex items-center gap-2 font-mono text-xs text-nexora-amber">
                      <input
                        type="checkbox"
                        checked={ceoApproved}
                        onChange={(e) => setCeoApproved(e.target.checked)}
                        className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      />
                      Je valide explicitement en tant que CEO (requis pour mise en file)
                    </label>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => setConfirmOpen(true)}
                    disabled={busy}
                    className="rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    Appliquer la transition
                  </button>
                </section>
              ) : null}

              {/* Ajout au journal */}
              <form onSubmit={handleAddLog} className="nexora-panel space-y-3 rounded-2xl p-5">
                <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  Ajouter un rapport, commentaire ou livrable
                </h2>
                <div className="grid gap-3 sm:grid-cols-3">
                  <select
                    aria-label="Type d'entrée"
                    value={logType}
                    onChange={(e) =>
                      setLogType(e.target.value as "progress" | "comment" | "report" | "error")
                    }
                    className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    <option value="progress">Avancement</option>
                    <option value="comment">Commentaire</option>
                    <option value="report">Rapport</option>
                    <option value="error">Erreur</option>
                  </select>
                  <input
                    aria-label="Libellé du livrable"
                    placeholder="Libellé livrable (optionnel)"
                    value={delLabel}
                    onChange={(e) => setDelLabel(e.target.value)}
                    className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                  <input
                    aria-label="Chemin ou URL du livrable"
                    placeholder="Chemin / URL livrable (optionnel)"
                    value={delLoc}
                    onChange={(e) => setDelLoc(e.target.value)}
                    className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                </div>
                <div className="flex gap-2">
                  <input
                    aria-label="Message de suivi"
                    placeholder="Avancement, commentaire ou rapport..."
                    value={logMessage}
                    onChange={(e) => setLogMessage(e.target.value)}
                    className="flex-1 rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                  <button
                    type="submit"
                    disabled={busy}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-white hover:border-nexora-cyan disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    <Send className="h-3.5 w-3.5" />
                    Ajouter
                  </button>
                </div>
              </form>
            </div>

            {/* Colonne droite */}
            <aside className="space-y-4">
              <section className="nexora-panel space-y-3 rounded-2xl p-5">
                <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  <GitBranch className="h-4 w-4 text-nexora-violet" />
                  Sous-tâches &amp; Dépendances
                </h2>
                <div>
                  <p className="font-mono text-[11px] text-nexora-muted">
                    Prérequis ({detail.dependencies.length})
                  </p>
                  {detail.dependencies.length === 0 ? (
                    <p className="text-xs text-nexora-muted">Aucun prérequis.</p>
                  ) : (
                    <ul className="mt-1 space-y-1 text-xs">
                      {detail.dependencies.map((d) => (
                        <li key={d.id}>
                          <Link
                            href={`/missions/${d.id}`}
                            className="text-nexora-cyan hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          >
                            {d.title} ({STATUS_LABELS[d.status] ?? d.status})
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div>
                  <p className="font-mono text-[11px] text-nexora-muted">
                    Sous-tâches ({detail.subtasks.length})
                  </p>
                  {detail.subtasks.length === 0 ? (
                    <p className="text-xs text-nexora-muted">Aucune sous-tâche.</p>
                  ) : (
                    <ul className="mt-1 space-y-1 text-xs">
                      {detail.subtasks.map((s) => (
                        <li key={s.id}>
                          <Link
                            href={`/missions/${s.id}`}
                            className="text-nexora-cyan hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          >
                            {s.title} ({STATUS_LABELS[s.status] ?? s.status})
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </section>

              <section className="nexora-panel space-y-3 rounded-2xl p-5">
                <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  <ShieldCheck className="h-4 w-4 text-nexora-emerald" />
                  Compétences associées ({missionSkills.filter((s) => s.is_active).length})
                </h2>
                {missionSkills.length === 0 ? (
                  <p className="text-xs text-nexora-muted">
                    Aucune compétence associée à cette mission.
                  </p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {missionSkills.map((ms) => (
                      <li
                        key={ms.id}
                        className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 px-3 py-2"
                      >
                        <div className="flex items-center justify-between font-mono text-[11px]">
                          <span className="text-white">{ms.skill_slug}</span>
                          <span className={ms.is_active ? "text-nexora-emerald" : "text-nexora-pink"}>
                            {ms.is_active ? "Active" : "Inactive"}
                          </span>
                        </div>
                        <p className="mt-0.5 truncate font-mono text-[10px] text-nexora-muted">
                          Empreinte vérifiée : {ms.sha256_verified?.slice(0, 16) ?? "—"}…
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
                {approvedCatalog.length > 0 ? (
                  <div className="space-y-2 border-t border-nexora-border pt-2">
                    <p className="font-mono text-[10px] uppercase text-nexora-muted">
                      Associer des compétences approuvées :
                    </p>
                    <div className="max-h-32 space-y-1 overflow-y-auto text-xs">
                      {approvedCatalog.map((sk) => {
                        const checked = selectedSkillIds.includes(sk.id);
                        return (
                          <label key={sk.id} className="flex items-center gap-2 text-nexora-text">
                            <input
                              type="checkbox"
                              aria-label={`Associer la compétence ${sk.slug}`}
                              checked={checked}
                              onChange={(e) => {
                                setSelectedSkillIds((prev) =>
                                  e.target.checked
                                    ? [...prev, sk.id]
                                    : prev.filter((id) => id !== sk.id),
                                );
                              }}
                              className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                            />
                            <span className="font-mono text-[11px]">{sk.slug}</span>
                          </label>
                        );
                      })}
                    </div>
                    <button
                      type="button"
                      disabled={busy || selectedSkillIds.length === 0}
                      onClick={() => void handleProjectSkills()}
                      className="rounded-xl border border-nexora-emerald/50 bg-nexora-emerald/15 px-3 py-1.5 font-mono text-xs text-nexora-emerald disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    >
                      Appliquer la sélection
                    </button>
                  </div>
                ) : null}
              </section>

              <section className="nexora-panel space-y-3 rounded-2xl p-5">
                <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  <History className="h-4 w-4 text-nexora-cyan" />
                  Historique ({detail.logs.length})
                </h2>
                <div className="max-h-96 space-y-2.5 overflow-y-auto pr-1">
                  {detail.logs.map((entry) => (
                    <div
                      key={entry.id}
                      className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3 text-xs"
                    >
                      <div className="flex justify-between gap-2 font-mono text-[10px] text-nexora-muted">
                        <span>{LOG_TYPE_LABELS[entry.entry_type] ?? entry.entry_type}</span>
                        <span>{new Date(entry.created_at).toLocaleString("fr-FR")}</span>
                      </div>
                      <p className="mt-1 text-nexora-text">{entry.message}</p>
                    </div>
                  ))}
                </div>
              </section>
            </aside>
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Confirmer le changement de statut"
        description={`La mission passera à « ${STATUS_LABELS[targetStatus] ?? targetStatus} » si toutes les règles et dépendances sont respectées.`}
        confirmLabel="Valider"
        busy={busy}
        onConfirm={() => void executeTransition()}
        onCancel={() => setConfirmOpen(false)}
      />

      <ConfirmDialog
        open={confirmCancelPrepOpen}
        title="Annuler la préparation d'exécution"
        description="Les sessions préparées pour cette mission seront réinitialisées. Vous pourrez la préparer à nouveau ultérieurement."
        confirmLabel="Annuler la préparation"
        destructive
        busy={busy}
        onConfirm={() => void handleCancelPreparation()}
        onCancel={() => setConfirmCancelPrepOpen(false)}
      />
    </AppShell>
  );
}
