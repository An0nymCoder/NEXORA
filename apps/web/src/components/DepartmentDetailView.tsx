"use client";

import { ArrowLeft, CheckCircle2, Lock, Save, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { DepartmentDetailResponse, EventEnvelope } from "@/lib/types";

interface DepartmentDetailViewProps {
  departmentId: string;
  userEmail: string;
}

const AGENT_STATUS_LABELS: Record<string, string> = {
  available: "Disponible",
  active: "Actif",
  ready: "Prêt",
  idle: "En veille",
  busy: "Occupé",
  working: "En mission",
  planning: "Planification",
  collaborating: "En collaboration",
  waiting: "En attente",
  paused: "En pause",
  offline: "Hors ligne",
  disabled: "En réserve",
  planned: "Planifié",
};

function formatAgentStatus(status: string, isEnabled: boolean): string {
  if (!isEnabled) return "En réserve";
  return AGENT_STATUS_LABELS[status.toLowerCase()] ?? status;
}

export function DepartmentDetailView({ departmentId, userEmail }: DepartmentDetailViewProps) {
  const router = useRouter();
  const [detail, setDetail] = useState<DepartmentDetailResponse | null>(null);
  const [name, setName] = useState("");
  const [mission, setMission] = useState("");
  const [colorHex, setColorHex] = useState("#4fd1ff");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmAction, setConfirmAction] = useState<"save" | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadDetail = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const data = await apiRequest<DepartmentDetailResponse>(`/api/departments/${departmentId}`);
        setDetail(data);
        setName(data.department.name);
        setMission(data.department.mission);
        setColorHex(data.department.color_hex);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        setError(err instanceof ApiError ? err.message : "Impossible de charger ce département.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [departmentId, router],
  );

  useEffect(() => {
    void loadDetail(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadDetail]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        (event.type === "department.updated" && event.aggregate_id === departmentId) ||
        event.type === "agent.updated"
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadDetail(true);
        }, 300);
      }
    },
    [departmentId, loadDetail],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  function handleSaveSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (name.trim().length < 2) {
      setError("Le nom du département doit contenir au moins 2 caractères.");
      return;
    }
    if (mission.trim().length < 5) {
      setError("La mission doit contenir au moins 5 caractères.");
      return;
    }
    if (!/^#[0-9a-fA-F]{6}$/.test(colorHex.trim())) {
      setError("La couleur doit être au format hexadécimal (#RRGGBB).");
      return;
    }
    setConfirmAction("save");
  }

  async function executeSave() {
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<DepartmentDetailResponse>(
        `/api/departments/${departmentId}`,
        {
          method: "PATCH",
          body: {
            name: name.trim(),
            mission: mission.trim(),
            color_hex: colorHex.trim(),
          },
        },
      );
      setDetail(updated);
      setConfirmAction(null);
      setNotice("Département mis à jour, audité et diffusé en temps réel.");
    } catch (err) {
      setConfirmAction(null);
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Échec de la mise à jour.");
    } finally {
      setSaving(false);
    }
  }

  async function executeDelete() {
    setDeleting(true);
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/departments/${departmentId}`, { method: "DELETE" });
      setConfirmAction(null);
      router.push("/organization");
      router.refresh();
    } catch (err) {
      setConfirmAction(null);
      if (err instanceof ApiError && err.status === 401) {
        router.push("/login");
        router.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Suppression refusée.");
    } finally {
      setDeleting(false);
    }
  }

  const deleteBlocked = Boolean(
    detail && (!detail.department.is_operational || detail.agents.length > 0),
  );
  const deleteBlockedReason = !detail
    ? ""
    : !detail.department.is_operational
      ? "La direction transversale est protégée et ne peut pas être supprimée."
      : detail.agents.length > 0
        ? `Suppression impossible : ${detail.agents.length} agent(s) sont encore rattaché(s) à ce département.`
        : "Supprimer ce département";

  const pickerValue = /^#[0-9a-fA-F]{6}$/.test(colorHex.trim()) ? colorHex.trim() : "#4fd1ff";

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Link
              href="/organization"
              className="inline-flex items-center gap-1.5 font-mono text-xs text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Retour à l&apos;organisation
            </Link>
            <h1 className="mt-2 text-2xl font-semibold text-white">
              {detail?.department.name ?? "Département"}
            </h1>
          </div>

          {detail ? (
            <span
              className="rounded-full border px-3 py-1 font-mono text-xs"
              style={{
                borderColor: detail.department.color_hex,
                color: detail.department.color_hex,
              }}
            >
              {detail.department.is_operational
                ? "Département opérationnel"
                : "Direction transversale"}
            </span>
          ) : null}
        </div>

        {error ? (
          <div
            role="alert"
            className="rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink"
          >
            {error}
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
            Chargement des détails du département...
          </div>
        ) : detail ? (
          <div className="grid gap-6 lg:grid-cols-3">
            <form
              onSubmit={handleSaveSubmit}
              className="nexora-panel space-y-4 rounded-2xl p-6 lg:col-span-2"
            >
              <h2 className="text-lg font-semibold text-white">Informations administrables</h2>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="dept-name"
                    className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted"
                  >
                    Nom
                  </label>
                  <input
                    id="dept-name"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                </div>
                <div>
                  <label
                    htmlFor="dept-color"
                    className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted"
                  >
                    Couleur (#RRGGBB)
                  </label>
                  <div className="flex items-center gap-2">
                    <input
                      type="color"
                      aria-label="Sélecteur visuel de couleur du département"
                      value={pickerValue}
                      onChange={(e) => setColorHex(e.target.value)}
                      className="h-10 w-12 shrink-0 cursor-pointer rounded-xl border border-nexora-border bg-[#0d0e1f] p-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    />
                    <input
                      id="dept-color"
                      value={colorHex}
                      onChange={(e) => setColorHex(e.target.value)}
                      className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2 font-mono text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    />
                  </div>
                </div>
              </div>

              <div>
                <label
                  htmlFor="dept-mission"
                  className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted"
                >
                  Mission
                </label>
                <textarea
                  id="dept-mission"
                  rows={4}
                  value={mission}
                  onChange={(e) => setMission(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2.5 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-2 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <Save className="h-3.5 w-3.5" />
                  Enregistrer
                </button>

                <button
                  type="button"
                  onClick={() => setConfirmAction("delete")}
                  disabled={deleting || deleteBlocked}
                  title={deleteBlockedReason}
                  className="inline-flex items-center gap-2 rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-4 py-2 font-mono text-xs text-nexora-pink transition hover:bg-nexora-pink/20 disabled:cursor-not-allowed disabled:opacity-45 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Supprimer le département
                </button>
              </div>
            </form>

            <div className="nexora-panel space-y-4 rounded-2xl p-6">
              <h2 className="text-lg font-semibold text-white">Responsable &amp; Rattachements</h2>
              {detail.lead ? (
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/70 p-4">
                  <p className="font-mono text-[11px] uppercase text-nexora-muted">Responsable</p>
                  <p className="mt-1 font-semibold text-white">{detail.lead.display_name}</p>
                  <p className="font-mono text-xs text-nexora-muted">{detail.lead.role_title}</p>
                  <Link
                    href={`/agents/${detail.lead.id}`}
                    className="mt-2 inline-block font-mono text-xs text-nexora-cyan hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    Consulter sa fiche →
                  </Link>
                </div>
              ) : null}

              <div className="space-y-2">
                <p className="font-mono text-xs uppercase text-nexora-muted">
                  Agents rattachés ({detail.agents.length})
                </p>
                {detail.agents.map((ag) => (
                  <Link
                    key={ag.id}
                    href={`/agents/${ag.id}`}
                    className="flex items-center justify-between gap-2 rounded-xl border border-nexora-border/70 bg-nexora-bg/50 px-3 py-2 text-xs hover:border-white/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-medium text-white">{ag.display_name}</p>
                      <p className="font-mono text-[10px] text-nexora-muted">
                        {ag.is_lead ? "Responsable" : "Spécialiste"}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          ag.is_enabled
                            ? "border-nexora-emerald/40 text-nexora-emerald"
                            : "border-nexora-border text-nexora-muted"
                        }`}
                      >
                        {formatAgentStatus(ag.status, ag.is_enabled)}
                      </span>
                      {!ag.is_executable ? (
                        <span
                          title="Exécution autonome verrouillée"
                          className="text-nexora-amber"
                        >
                          <Lock className="h-3 w-3" />
                        </span>
                      ) : null}
                    </div>
                  </Link>
                ))}
              </div>
            </div>
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={confirmAction === "save"}
        title="Confirmer la modification du département"
        description="Les modifications seront enregistrées, auditées et diffusées en temps réel."
        confirmLabel="Confirmer"
        busy={saving}
        onConfirm={() => void executeSave()}
        onCancel={() => setConfirmAction(null)}
      />

      <ConfirmDialog
        open={confirmAction === "delete"}
        title="Supprimer ce département"
        description="Cette action supprimera définitivement le département sélectionné s'il n'a aucun agent rattaché."
        confirmLabel="Confirmer la suppression"
        destructive
        busy={deleting}
        onConfirm={() => void executeDelete()}
        onCancel={() => setConfirmAction(null)}
      />
    </AppShell>
  );
}
