"use client";

import { ArrowLeft, CheckCircle2, GitBranch, History, Send, ShieldAlert, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  EventEnvelope,
  MissionDetailResponse,
  MissionSkillSelectionItem,
  MissionStatus,
  SkillListResponse,
  SkillSummary,
} from "@/lib/types";

interface MissionDetailViewProps {
  missionId: string;
  userEmail: string;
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

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<MissionDetailResponse>(`/api/missions/${missionId}`);
      setDetail(res);
      const [projSkills, skillsCat] = await Promise.all([
        apiRequest<MissionSkillSelectionItem[]>(`/api/skills/missions/${missionId}`).catch(
          () => [],
        ),
        apiRequest<SkillListResponse>("/api/skills?status=APPROVED").catch(() => null),
      ]);
      setMissionSkills(projSkills);
      setApprovedCatalog(skillsCat?.items ?? []);
      setSelectedSkillIds(projSkills.filter((s) => s.is_active).map((s) => s.skill_id));
      const options = NEXT_STATUS_OPTIONS[res.mission.status] ?? [];
      if (options.length > 0) {
        setTargetStatus(options[0]);
      }
      setExecSummary(res.mission.execution_summary ?? "");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Impossible de charger la mission.");
    } finally {
      setLoading(false);
    }
  }, [missionId, router]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (event.aggregate_id === missionId || event.type.startsWith("mission.")) {
        void loadDetail();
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
      setTransitionNote("");
      setConfirmOpen(false);
      setNotice(`Statut mis à jour vers '${updated.mission.status}'.`);
    } catch (err) {
      setConfirmOpen(false);
      setError(err instanceof ApiError ? err.message : "Transition refusée.");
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
      setError(err instanceof ApiError ? err.message : "Ajout impossible.");
    } finally {
      setBusy(false);
    }
  }

  const m = detail?.mission;
  const availableTransitions = m ? (NEXT_STATUS_OPTIONS[m.status] ?? []) : [];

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
      setNotice(`${updated.length} skill(s) approuvé(s) projeté(s) dans le workspace isolé.`);
      await loadDetail();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Projection des skills refusée.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Link
              href="/missions"
              className="inline-flex items-center gap-1.5 font-mono text-xs text-nexora-muted hover:text-white"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Retour aux missions
            </Link>
            <h1 className="mt-2 text-2xl font-semibold text-white">
              {m?.title ?? "Détail mission"}
            </h1>
            {m ? (
              <p className="mt-1 font-mono text-xs text-nexora-muted">
                {m.department_name} → {m.assigned_agent_name} · Priorité {m.priority}
              </p>
            ) : null}
          </div>

          {m ? (
            <div className="flex items-center gap-2 font-mono text-xs">
              {m.requires_ceo_approval ? (
                <span className="inline-flex items-center gap-1 rounded-full border border-nexora-amber/50 bg-nexora-amber/10 px-3 py-1 text-nexora-amber">
                  <ShieldAlert className="h-3.5 w-3.5" />
                  Validation CEO requise
                </span>
              ) : null}
              <span className="rounded-full border border-nexora-cyan/60 bg-nexora-cyan/15 px-3 py-1 text-nexora-cyan">
                Statut : {m.status}
              </span>
            </div>
          ) : null}
        </div>

        {error ? (
          <div role="alert" className="rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink">
            {error}
          </div>
        ) : null}

        {notice ? (
          <div role="status" className="flex items-center gap-2 rounded-2xl border border-nexora-emerald/50 bg-nexora-emerald/10 p-4 text-sm text-nexora-emerald">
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
              <section className="nexora-panel rounded-2xl p-5 space-y-3">
                <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  Objectif &amp; Demande d&apos;origine
                </h2>
                <p className="text-sm text-white">{m.objective}</p>
                <p className="text-xs text-nexora-muted">
                  Demande CEO : {m.original_ceo_request}
                </p>
                {m.expected_result ? (
                  <p className="text-xs text-nexora-cyan">Résultat attendu : {m.expected_result}</p>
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

              {/* Transitions de statut */}
              {availableTransitions.length > 0 ? (
                <section className="nexora-panel rounded-2xl p-5 space-y-4">
                  <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                    Faire évoluer le statut (machine à états)
                  </h2>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <select
                      aria-label="Statut cible"
                      value={targetStatus}
                      onChange={(e) => setTargetStatus(e.target.value as MissionStatus)}
                      className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white"
                    >
                      {availableTransitions.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                    <input
                      aria-label="Note de transition"
                      placeholder="Note justificative..."
                      value={transitionNote}
                      onChange={(e) => setTransitionNote(e.target.value)}
                      className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white"
                    />
                  </div>
                  <textarea
                    aria-label="Résumé d'exécution"
                    rows={2}
                    placeholder="Résumé d'exécution (optionnel)..."
                    value={execSummary}
                    onChange={(e) => setExecSummary(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white"
                  />
                  {m.status === "awaiting_approval" ? (
                    <label className="flex items-center gap-2 font-mono text-xs text-nexora-amber">
                      <input
                        type="checkbox"
                        checked={ceoApproved}
                        onChange={(e) => setCeoApproved(e.target.checked)}
                      />
                      Je valide explicitement en tant que CEO (requis pour passer à queued)
                    </label>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => setConfirmOpen(true)}
                    disabled={busy}
                    className="rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs text-nexora-cyan hover:bg-nexora-cyan/25"
                  >
                    Appliquer la transition
                  </button>
                </section>
              ) : null}

              {/* Ajout au journal */}
              <form onSubmit={handleAddLog} className="nexora-panel rounded-2xl p-5 space-y-3">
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
                    className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white"
                  >
                    <option value="progress">progress</option>
                    <option value="comment">comment</option>
                    <option value="report">report</option>
                    <option value="error">error</option>
                  </select>
                  <input
                    placeholder="Libellé livrable (optionnel)"
                    value={delLabel}
                    onChange={(e) => setDelLabel(e.target.value)}
                    className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white"
                  />
                  <input
                    placeholder="Chemin / URL livrable (optionnel)"
                    value={delLoc}
                    onChange={(e) => setDelLoc(e.target.value)}
                    className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white"
                  />
                </div>
                <div className="flex gap-2">
                  <input
                    aria-label="Message de suivi"
                    placeholder="Avancement, commentaire ou rapport..."
                    value={logMessage}
                    onChange={(e) => setLogMessage(e.target.value)}
                    className="flex-1 rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-sm text-white"
                  />
                  <button
                    type="submit"
                    disabled={busy}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-white hover:border-nexora-cyan"
                  >
                    <Send className="h-3.5 w-3.5" />
                    Ajouter
                  </button>
                </div>
              </form>
            </div>

            {/* Colonne droite : dépendances, sous-tâches et historique */}
            <aside className="space-y-4">
              <section className="nexora-panel rounded-2xl p-5 space-y-3">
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
                          <Link href={`/missions/${d.id}`} className="text-nexora-cyan hover:underline">
                            {d.title} ({d.status})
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
                          <Link href={`/missions/${s.id}`} className="text-nexora-cyan hover:underline">
                            {s.title} ({s.status})
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </section>

              <section className="nexora-panel rounded-2xl p-5 space-y-3">
                <h2 className="flex items-center gap-2 font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  <ShieldCheck className="h-4 w-4 text-nexora-emerald" />
                  Skills approuvés projetés ({missionSkills.filter((s) => s.is_active).length})
                </h2>
                {missionSkills.length === 0 ? (
                  <p className="text-xs text-nexora-muted">
                    Aucun skill projeté dans ce workspace de mission.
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
                            {ms.skill_status}
                          </span>
                        </div>
                        <p className="mt-0.5 truncate font-mono text-[10px] text-nexora-muted">
                          SHA-256 vérifié : {ms.sha256_verified.slice(0, 16)}…
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
                {approvedCatalog.length > 0 ? (
                  <div className="space-y-2 border-t border-nexora-border pt-2">
                    <p className="font-mono text-[10px] uppercase text-nexora-muted">
                      Projeter des skills APPROVED :
                    </p>
                    <div className="max-h-32 space-y-1 overflow-y-auto text-xs">
                      {approvedCatalog.map((sk) => {
                        const checked = selectedSkillIds.includes(sk.id);
                        return (
                          <label key={sk.id} className="flex items-center gap-2 text-nexora-text">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) => {
                                setSelectedSkillIds((prev) =>
                                  e.target.checked
                                    ? [...prev, sk.id]
                                    : prev.filter((id) => id !== sk.id),
                                );
                              }}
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
                      className="rounded-xl border border-nexora-emerald/50 bg-nexora-emerald/15 px-3 py-1.5 font-mono text-xs text-nexora-emerald disabled:opacity-50"
                    >
                      Projeter dans workspace
                    </button>
                  </div>
                ) : null}
              </section>

              <section className="nexora-panel rounded-2xl p-5 space-y-3">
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
                      <div className="flex justify-between font-mono text-[10px] text-nexora-muted">
                        <span>{entry.entry_type}</span>
                        <span>{new Date(entry.created_at).toLocaleTimeString("fr-FR")}</span>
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
        description={`La mission passera à '${targetStatus}' si toutes les règles de machine à états et dépendances sont respectées.`}
        confirmLabel="Valider"
        busy={busy}
        onConfirm={() => void executeTransition()}
        onCancel={() => setConfirmOpen(false)}
      />
    </AppShell>
  );
}
