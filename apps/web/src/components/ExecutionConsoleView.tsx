"use client";

import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  CloudUpload,
  HardDrive,
  Lock,
  PackageCheck,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  TerminalSquare,
  Unlock,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type ChangeEvent, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  DeliverableStorageMeta,
  DeliverableSyncResponse,
  DriveStorageStatusResponse,
  ExecutionPrepareResponse,
  ExecutionRecoveryResponse,
  MissionApprovalBindingResponse,
  MissionDeliverable,
  MissionListResponse,
  MissionSummary,
  OutboxEntry,
  OutboxMetrics,
  OutboxPendingResponse,
  RuntimeSessionSummary,
  RuntimeStatusResponse,
} from "@/lib/types";

interface ExecutionConsoleViewProps {
  userEmail: string;
}

type ConfirmAction =
  | { kind: "authorize"; mission: MissionSummary }
  | { kind: "cancel-prep"; mission: MissionSummary }
  | { kind: "reconcile" }
  | null;

const SESSION_STATUS_LABELS: Record<string, { label: string; className: string }> = {
  pending: { label: "En attente", className: "border-nexora-muted/40 text-nexora-muted" },
  running: { label: "En cours", className: "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan" },
  waiting_permission: {
    label: "Validation requise",
    className: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  },
  completed: {
    label: "Terminée",
    className: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  },
  failed: { label: "Échouée", className: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink" },
  interrupted: {
    label: "Interrompue",
    className: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  },
  timed_out: { label: "Expirée", className: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink" },
};

const DELIVERABLE_STATUS_LABELS: Record<string, { label: string; className: string }> = {
  pending: { label: "À valider", className: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber" },
  pending_validation: {
    label: "À valider",
    className: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  },
  validated: {
    label: "Validé",
    className: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  },
  rejected: { label: "Rejeté", className: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink" },
};

const STORAGE_SYNC_LABELS: Record<string, { label: string; className: string }> = {
  synced: {
    label: "Synchronisé Drive",
    className: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  },
  local_only: {
    label: "Local uniquement",
    className: "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan",
  },
  sync_failed: {
    label: "Échec sync Drive",
    className: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  },
  disabled: {
    label: "Sync désactivée",
    className: "border-nexora-border text-nexora-muted",
  },
};

function readStorageMeta(payload: Record<string, unknown>): DeliverableStorageMeta | null {
  const raw = payload.storage;
  if (!raw || typeof raw !== "object") return null;
  const candidate = raw as Record<string, unknown>;
  if (typeof candidate.relative_path !== "string" || typeof candidate.sync_status !== "string") {
    return null;
  }
  return candidate as unknown as DeliverableStorageMeta;
}

function formatBytes(bytes: number | undefined): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} Ko`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} Mo`;
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = typeof reader.result === "string" ? reader.result : "";
      const commaIdx = result.indexOf(",");
      resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
    };
    reader.onerror = () => reject(new Error("Impossible de lire le fichier sélectionné."));
    reader.readAsDataURL(file);
  });
}

function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("fr-FR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function readTokenTotal(usageStats: Record<string, unknown>): number {
  const total = usageStats.total_tokens;
  return typeof total === "number" && Number.isFinite(total) ? total : 0;
}

export function ExecutionConsoleView({ userEmail }: ExecutionConsoleViewProps) {
  const [runtimeStatus, setRuntimeStatus] = useState<RuntimeStatusResponse | null>(null);
  const [storageStatus, setStorageStatus] = useState<DriveStorageStatusResponse | null>(null);
  const [sessions, setSessions] = useState<RuntimeSessionSummary[]>([]);
  const [missions, setMissions] = useState<MissionSummary[]>([]);
  const [outboxMetrics, setOutboxMetrics] = useState<OutboxMetrics | null>(null);
  const [pendingEntries, setPendingEntries] = useState<OutboxEntry[]>([]);
  const [failedEntries, setFailedEntries] = useState<OutboxEntry[]>([]);
  const [outboxTab, setOutboxTab] = useState<"pending" | "failed">("failed");

  const [selectedMissionId, setSelectedMissionId] = useState<string>("");
  const [deliverables, setDeliverables] = useState<MissionDeliverable[]>([]);
  const [loadingDeliverables, setLoadingDeliverables] = useState(false);

  const [deliverableMode, setDeliverableMode] = useState<"ref" | "drive">("drive");
  const [newTitle, setNewTitle] = useState("");
  const [newType, setNewType] = useState("report");
  const [newSummary, setNewSummary] = useState("");
  const [newUri, setNewUri] = useState("");
  const [uploadFilename, setUploadFilename] = useState("livrable.md");
  const [uploadText, setUploadText] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [syncNow, setSyncNow] = useState(true);
  const [creatingDeliverable, setCreatingDeliverable] = useState(false);

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);
  const [recoveryReport, setRecoveryReport] = useState<ExecutionRecoveryResponse | null>(null);
  const [confirmAction, setConfirmAction] = useState<ConfirmAction>(null);

  const loadAll = useCallback(async () => {
    setErrorMsg(null);
    const [statusRes, storageRes, sessionsRes, missionsRes, metricsRes, pendingRes, failedRes] =
      await Promise.allSettled([
        apiRequest<RuntimeStatusResponse>("/api/runtime/status"),
        apiRequest<DriveStorageStatusResponse>("/api/execution/storage/status"),
        apiRequest<RuntimeSessionSummary[]>("/api/runtime/sessions?limit=50"),
        apiRequest<MissionListResponse>("/api/missions"),
        apiRequest<OutboxMetrics>("/api/events/outbox/metrics"),
        apiRequest<OutboxPendingResponse>("/api/events/outbox/pending?status_filter=pending&limit=50"),
        apiRequest<OutboxPendingResponse>("/api/events/outbox/pending?status_filter=failed&limit=50"),
      ]);

    const errors: string[] = [];
    if (statusRes.status === "fulfilled") setRuntimeStatus(statusRes.value);
    else errors.push(statusRes.reason instanceof Error ? statusRes.reason.message : "Statut indisponible");

    if (storageRes.status === "fulfilled") setStorageStatus(storageRes.value);
    else setStorageStatus(null);

    if (sessionsRes.status === "fulfilled") setSessions(sessionsRes.value);
    else errors.push(sessionsRes.reason instanceof Error ? sessionsRes.reason.message : "Sessions indisponibles");

    if (missionsRes.status === "fulfilled") {
      setMissions(missionsRes.value.items);
      setSelectedMissionId((current) =>
        current && missionsRes.value.items.some((m) => m.id === current)
          ? current
          : missionsRes.value.items[0]?.id ?? "",
      );
    } else {
      errors.push(missionsRes.reason instanceof Error ? missionsRes.reason.message : "Missions indisponibles");
    }

    if (metricsRes.status === "fulfilled") setOutboxMetrics(metricsRes.value);
    if (pendingRes.status === "fulfilled") setPendingEntries(pendingRes.value.items);
    if (failedRes.status === "fulfilled") setFailedEntries(failedRes.value.items);

    if (errors.length > 0) {
      setErrorMsg(errors[0]);
    }
    setLoading(false);
  }, []);

  const loadDeliverables = useCallback(async (missionId: string) => {
    if (!missionId) {
      setDeliverables([]);
      return;
    }
    setLoadingDeliverables(true);
    try {
      const items = await apiRequest<MissionDeliverable[]>(
        `/api/execution/missions/${encodeURIComponent(missionId)}/deliverables`,
      );
      setDeliverables(items);
    } catch (error) {
      setDeliverables([]);
      setErrorMsg(
        error instanceof ApiError ? error.message : "Impossible de charger les livrables.",
      );
    } finally {
      setLoadingDeliverables(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (selectedMissionId) {
      void loadDeliverables(selectedMissionId);
    }
  }, [selectedMissionId, loadDeliverables]);

  const { status: liveStatus, reconnect: reconnectLive } = useNexoraEvents({
    enabled: true,
    debounceMs: 400,
    onEvent: (event) => {
      if (
        event.type.startsWith("runtime.") ||
        event.type.startsWith("mission.") ||
        event.type === "system.health_changed"
      ) {
        void loadAll();
      }
    },
  });

  const selectedMission = useMemo(
    () => missions.find((m) => m.id === selectedMissionId) ?? null,
    [missions, selectedMissionId],
  );

  const activeSessionsCount = useMemo(
    () => sessions.filter((s) => s.status === "running" || s.status === "waiting_permission").length,
    [sessions],
  );

  async function runMissionAction(
    actionKey: string,
    fn: () => Promise<string>,
    refreshDeliverables = false,
  ) {
    setBusyAction(actionKey);
    setErrorMsg(null);
    setFeedbackMsg(null);
    try {
      const message = await fn();
      setFeedbackMsg(message);
      await loadAll();
      if (refreshDeliverables && selectedMissionId) {
        await loadDeliverables(selectedMissionId);
      }
    } catch (error) {
      setErrorMsg(
        error instanceof ApiError ? error.message : "Opération refusée par le serveur.",
      );
    } finally {
      setBusyAction(null);
      setConfirmAction(null);
    }
  }

  async function handleApproveMission(mission: MissionSummary) {
    await runMissionAction(`approve:${mission.id}`, async () => {
      const res = await apiRequest<MissionApprovalBindingResponse>(
        `/api/execution/missions/${encodeURIComponent(mission.id)}/approve`,
        { method: "POST" },
      );
      return `Approbation CEO enregistrée (plan v${res.plan_version}, état : ${res.execution_readiness}).`;
    });
  }

  async function handlePrepareMission(mission: MissionSummary) {
    await runMissionAction(`prepare:${mission.id}`, async () => {
      const res = await apiRequest<ExecutionPrepareResponse>(
        `/api/execution/missions/${encodeURIComponent(mission.id)}/prepare`,
        { method: "POST" },
      );
      return `Préparation effectuée : ${res.wave_count} vague(s), ${res.prepared_session_ids.length} session(s) préparée(s) (exécution auto : ${res.auto_execution_enabled ? "oui" : "non"}).`;
    });
  }

  async function handleConfirmAction() {
    if (!confirmAction) return;
    if (confirmAction.kind === "authorize") {
      const { mission } = confirmAction;
      await runMissionAction(`authorize:${mission.id}`, async () => {
        await apiRequest(
          `/api/execution/missions/${encodeURIComponent(mission.id)}/authorize`,
          { method: "POST" },
        );
        return `Exécution réelle autorisée pour « ${mission.title} ».`;
      });
    } else if (confirmAction.kind === "cancel-prep") {
      const { mission } = confirmAction;
      await runMissionAction(`cancel:${mission.id}`, async () => {
        await apiRequest(
          `/api/execution/missions/${encodeURIComponent(mission.id)}/cancel-preparation`,
          { method: "POST" },
        );
        return `Préparation annulée pour « ${mission.title} ».`;
      });
    } else if (confirmAction.kind === "reconcile") {
      await runMissionAction("reconcile", async () => {
        const report = await apiRequest<ExecutionRecoveryResponse>(
          "/api/execution/recovery/reconcile",
          { method: "POST" },
        );
        setRecoveryReport(report);
        return `Réconciliation terminée : ${report.recovered_session_ids.length} session(s) marquée(s), ${report.missions_needing_intervention.length} mission(s) à vérifier.`;
      });
    }
  }

  async function handleValidateDeliverable(id: string, decision: "validated" | "rejected") {
    await runMissionAction(
      `deliv:${id}`,
      async () => {
        await apiRequest<MissionDeliverable>(
          `/api/execution/deliverables/${encodeURIComponent(id)}/validate`,
          { method: "POST", body: { decision } },
        );
        return decision === "validated"
          ? "Livrable validé par la direction CEO."
          : "Livrable rejeté par la direction CEO.";
      },
      true,
    );
  }

  async function handleSyncDeliverableDrive(id: string) {
    await runMissionAction(
      `sync:${id}`,
      async () => {
        const res = await apiRequest<DeliverableSyncResponse>(
          `/api/execution/deliverables/${encodeURIComponent(id)}/sync-drive`,
          { method: "POST" },
        );
        if (res.sync_status === "synced") {
          return "Livrable copié vers Google Drive (NexoraDoc) via rclone copyto.";
        }
        throw new ApiError(
          res.sync_error || "Synchronisation Drive échouée (fichier conservé en local).",
          502,
        );
      },
      true,
    );
  }

  function handleFileSelected(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    setUploadFile(file);
    if (file) {
      setUploadFilename(file.name);
      if (!newTitle.trim()) {
        setNewTitle(file.name.replace(/\.[^/.]+$/, "").slice(0, 120));
      }
    }
  }

  async function handleStoreDeliverableDrive(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedMissionId || newTitle.trim().length < 2) {
      setErrorMsg("Sélectionnez une mission et renseignez un titre d'au moins 2 caractères.");
      return;
    }
    const maxBytes = storageStatus?.api_upload_max_bytes ?? 1_048_576;
    if (uploadFile && uploadFile.size > maxBytes) {
      setErrorMsg(`Fichier trop volumineux (${formatBytes(uploadFile.size)} > ${formatBytes(maxBytes)}).`);
      return;
    }
    if (!uploadFile && !uploadText.trim()) {
      setErrorMsg("Sélectionnez un fichier ou saisissez du contenu texte à déposer.");
      return;
    }
    setCreatingDeliverable(true);
    setErrorMsg(null);
    setFeedbackMsg(null);
    try {
      const body: Record<string, unknown> = {
        deliverable_type: newType,
        title: newTitle.trim(),
        filename: (uploadFile?.name || uploadFilename).trim() || "livrable.md",
        content_summary: newSummary.trim(),
        sync_now: syncNow,
      };
      if (uploadFile) {
        body.content_base64 = await fileToBase64(uploadFile);
        if (uploadFile.type) {
          body.content_type = uploadFile.type;
        }
      } else {
        body.content_text = uploadText;
        body.content_type = "text/markdown";
      }

      const saved = await apiRequest<MissionDeliverable>(
        `/api/execution/missions/${encodeURIComponent(selectedMissionId)}/deliverables/store`,
        { method: "POST", body },
      );
      const storage = readStorageMeta(saved.payload_json);
      setNewTitle("");
      setNewSummary("");
      setUploadText("");
      setUploadFile(null);
      setUploadFilename("livrable.md");
      if (storage?.sync_status === "synced") {
        setFeedbackMsg("Livrable enregistré dans NexoraDoc et copié sur Google Drive.");
      } else if (storage?.sync_status === "sync_failed") {
        setFeedbackMsg("Livrable enregistré en local (échec de copie Drive : reprise possible).");
      } else {
        setFeedbackMsg("Livrable enregistré localement dans NexoraDoc.");
      }
      await loadDeliverables(selectedMissionId);
    } catch (error) {
      setErrorMsg(
        error instanceof ApiError ? error.message : "Impossible de déposer le livrable.",
      );
    } finally {
      setCreatingDeliverable(false);
    }
  }

  async function handleCreateDeliverable(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedMissionId || newTitle.trim().length < 2) {
      setErrorMsg("Sélectionnez une mission et renseignez un titre d'au moins 2 caractères.");
      return;
    }
    setCreatingDeliverable(true);
    setErrorMsg(null);
    setFeedbackMsg(null);
    try {
      await apiRequest<MissionDeliverable>(
        `/api/execution/missions/${encodeURIComponent(selectedMissionId)}/deliverables`,
        {
          method: "POST",
          body: {
            deliverable_type: newType,
            title: newTitle.trim(),
            content_summary: newSummary.trim(),
            resource_uri: newUri.trim() || null,
          },
        },
      );
      setNewTitle("");
      setNewSummary("");
      setNewUri("");
      setFeedbackMsg("Livrable enregistré dans le registre.");
      await loadDeliverables(selectedMissionId);
    } catch (error) {
      setErrorMsg(
        error instanceof ApiError ? error.message : "Impossible d'enregistrer le livrable.",
      );
    } finally {
      setCreatingDeliverable(false);
    }
  }

  async function handleRequeueOutbox(entryId: string) {
    await runMissionAction(`requeue:${entryId}`, async () => {
      await apiRequest(`/api/events/outbox/${encodeURIComponent(entryId)}/requeue`, {
        method: "POST",
      });
      return "Événement remis en file d'attente.";
    });
  }

  const displayedOutbox = outboxTab === "failed" ? failedEntries : pendingEntries;

  return (
    <AppShell userEmail={userEmail} sseStatus={liveStatus} onReconnectSse={reconnectLive}>
      <div className="space-y-6">
        {/* Header & lock status */}
        <section className="nexora-panel rounded-2xl p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2.5">
                <TerminalSquare className="h-5 w-5 text-nexora-cyan" />
                <h1 className="text-xl font-semibold text-white">Exécution &amp; Livrables</h1>
                {runtimeStatus ? (
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 font-mono text-[11px] ${
                      runtimeStatus.runtime_enabled
                        ? "border-nexora-emerald/50 bg-nexora-emerald/15 text-nexora-emerald"
                        : "border-nexora-amber/50 bg-nexora-amber/15 text-nexora-amber"
                    }`}
                  >
                    {runtimeStatus.runtime_enabled ? (
                      <>
                        <Unlock className="h-3 w-3" />
                        Exécution autorisée
                      </>
                    ) : (
                      <>
                        <Lock className="h-3 w-3" />
                        Exécution verrouillée
                      </>
                    )}
                  </span>
                ) : null}
              </div>
              <p className="max-w-3xl text-sm text-nexora-muted">
                Pilotez la préparation des missions, la validation CEO des livrables, les sessions
                d&apos;exécution enregistrées, la file d&apos;événements et la réconciliation après
                incident.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void loadAll()}
                disabled={loading || busyAction !== null}
                className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-panel px-3.5 py-2 font-mono text-xs text-nexora-muted transition hover:border-nexora-cyan/50 hover:text-white disabled:opacity-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
                Actualiser
              </button>
              <button
                type="button"
                onClick={() => setConfirmAction({ kind: "reconcile" })}
                disabled={busyAction !== null}
                className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-amber/60 bg-nexora-amber/15 px-3.5 py-2 font-mono text-xs font-medium text-nexora-amber transition hover:bg-nexora-amber/25 disabled:opacity-50"
              >
                <ShieldAlert className="h-3.5 w-3.5" />
                Réconcilier après redémarrage
              </button>
            </div>
          </div>

          {runtimeStatus ? (
            <div className="mt-4 space-y-3 border-t border-nexora-border/70 pt-4 text-xs">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                  <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                    Moteur d&apos;exécution
                  </p>
                  <p className="mt-1 font-mono text-white">
                    {runtimeStatus.binary_present ? "Binaire détecté" : "Binaire absent"}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                  <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                    Politique d&apos;outils
                  </p>
                  <p className="mt-1 font-mono text-nexora-cyan">
                    {runtimeStatus.required_tool_permission}
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                  <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                    Concurrence max.
                  </p>
                  <p className="mt-1 font-mono text-white">
                    {runtimeStatus.max_concurrent_sessions} session(s)
                  </p>
                </div>
                <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                  <p className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                    Délai maximal
                  </p>
                  <p className="mt-1 font-mono text-white">
                    {runtimeStatus.default_timeout_seconds} s
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-nexora-border/70 bg-nexora-bg/40 px-3.5 py-2.5">
                <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                  <ShieldCheck className="h-3.5 w-3.5 text-nexora-emerald" />
                  <span className="text-white">
                    Sandbox : {runtimeStatus.sandbox_mode ?? "docker"} (réseau :{" "}
                    {runtimeStatus.sandbox_network_mode ?? "none"})
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] ${
                      runtimeStatus.sandbox_image_present
                        ? "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald"
                        : "border-nexora-border text-nexora-muted"
                    }`}
                  >
                    Image {runtimeStatus.sandbox_image_present ? "prête" : "absente"}
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] ${
                      runtimeStatus.seccomp_profile_present
                        ? "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald"
                        : "border-nexora-border text-nexora-muted"
                    }`}
                  >
                    Seccomp {runtimeStatus.seccomp_profile_present ? "actif" : "absent"}
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] ${
                      runtimeStatus.cgroup_v2_available
                        ? "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan"
                        : "border-nexora-border text-nexora-muted"
                    }`}
                  >
                    cgroups v2 {runtimeStatus.cgroup_v2_available ? "OK" : "indispo"}
                  </span>
                </div>
                {runtimeStatus.lot_1_agents && runtimeStatus.lot_1_agents.length > 0 ? (
                  <p className="font-mono text-[10px] text-nexora-muted">
                    Lot 1 prêt (verrouillé) : {runtimeStatus.lot_1_agents.join(" → ")}
                  </p>
                ) : null}
              </div>
            </div>
          ) : null}
        </section>

        {/* NexoraDoc local + rclone status */}
        {storageStatus ? (
          <section className="nexora-panel rounded-2xl p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <HardDrive className="h-4 w-4 text-nexora-cyan" />
                <div>
                  <h2 className="text-sm font-semibold text-white">
                    Stockage des livrables — NexoraDoc (Local + rclone)
                  </h2>
                  <p className="font-mono text-[11px] text-nexora-muted">
                    {storageStatus.rclone_remote || "Remote non configuré"} · mode :{" "}
                    {storageStatus.sync_mode} · max API :{" "}
                    {formatBytes(storageStatus.api_upload_max_bytes)}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-[10px]">
                <span
                  className={`rounded-full border px-2.5 py-0.5 ${
                    storageStatus.backend === "local_rclone"
                      ? "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald"
                      : "border-nexora-border text-nexora-muted"
                  }`}
                >
                  {storageStatus.backend === "local_rclone" ? "Actif" : "Désactivé"}
                </span>
                <span
                  className={`rounded-full border px-2.5 py-0.5 ${
                    storageStatus.local_root_exists && storageStatus.local_root_writable
                      ? "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald"
                      : "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber"
                  }`}
                >
                  Dossier local{" "}
                  {storageStatus.local_root_exists && storageStatus.local_root_writable
                    ? "accessible"
                    : "non prêt"}
                </span>
                <span
                  className={`rounded-full border px-2.5 py-0.5 ${
                    storageStatus.rclone_available && storageStatus.rclone_sync_enabled
                      ? "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan"
                      : "border-nexora-border text-nexora-muted"
                  }`}
                >
                  rclone{" "}
                  {storageStatus.rclone_available
                    ? storageStatus.rclone_sync_enabled
                      ? `prêt (${storageStatus.rclone_remote_name || "remote"})`
                      : "sync coupée"
                    : "absent"}
                </span>
              </div>
            </div>
          </section>
        ) : null}

        {/* Alerts */}
        {errorMsg ? (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-4 py-3 text-sm text-nexora-pink"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        ) : null}
        {feedbackMsg ? (
          <div
            role="status"
            className="flex items-start gap-2.5 rounded-xl border border-nexora-emerald/50 bg-nexora-emerald/10 px-4 py-3 text-sm text-nexora-emerald"
          >
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{feedbackMsg}</span>
          </div>
        ) : null}

        {recoveryReport ? (
          <section className="nexora-panel rounded-2xl border-nexora-amber/40 p-4 text-xs">
            <p className="font-mono uppercase tracking-wider text-nexora-amber">
              Rapport de réconciliation
            </p>
            <div className="mt-2 grid gap-2 sm:grid-cols-4">
              <div>
                <span className="text-nexora-muted">Sessions récupérées : </span>
                <span className="font-mono text-white">
                  {recoveryReport.recovered_session_ids.length}
                </span>
              </div>
              <div>
                <span className="text-nexora-muted">Missions à vérifier : </span>
                <span className="font-mono text-white">
                  {recoveryReport.missions_needing_intervention.length}
                </span>
              </div>
              <div>
                <span className="text-nexora-muted">File en attente : </span>
                <span className="font-mono text-white">{recoveryReport.pending_outbox_count}</span>
              </div>
              <div>
                <span className="text-nexora-muted">File en échec : </span>
                <span className="font-mono text-nexora-pink">
                  {recoveryReport.failed_outbox_count}
                </span>
              </div>
            </div>
          </section>
        ) : null}

        {/* KPI Cards */}
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="nexora-panel rounded-2xl p-4">
            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              Sessions actives
            </p>
            <p className="mt-2 font-mono text-2xl font-bold text-nexora-cyan">
              {activeSessionsCount}
            </p>
            <p className="mt-1 text-xs text-nexora-muted">{sessions.length} au total</p>
          </div>
          <div className="nexora-panel rounded-2xl p-4">
            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              File en attente
            </p>
            <p className="mt-2 font-mono text-2xl font-bold text-white">
              {outboxMetrics?.pending_count ?? "—"}
            </p>
            <p className="mt-1 text-xs text-nexora-muted">
              Publiés : {outboxMetrics?.published_count ?? 0}
            </p>
          </div>
          <div className="nexora-panel rounded-2xl p-4">
            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              Événements en échec
            </p>
            <p
              className={`mt-2 font-mono text-2xl font-bold ${
                (outboxMetrics?.failed_count ?? 0) > 0 ? "text-nexora-pink" : "text-nexora-emerald"
              }`}
            >
              {outboxMetrics?.failed_count ?? "—"}
            </p>
            <p className="mt-1 text-xs text-nexora-muted">File de reprise manuelle</p>
          </div>
          <div className="nexora-panel rounded-2xl p-4">
            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              Âge max en attente
            </p>
            <p className="mt-2 font-mono text-2xl font-bold text-white">
              {outboxMetrics ? `${outboxMetrics.oldest_pending_age_seconds.toFixed(1)} s` : "—"}
            </p>
            <p className="mt-1 text-xs text-nexora-muted">Latence de diffusion</p>
          </div>
        </section>

        {/* Missions & Deliverables */}
        <div className="grid gap-6 xl:grid-cols-12">
          <section className="nexora-panel rounded-2xl p-5 xl:col-span-6">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ClipboardCheck className="h-4 w-4 text-nexora-violet" />
                <h2 className="text-base font-semibold text-white">Préparation des missions</h2>
              </div>
              <Link
                href="/missions"
                className="font-mono text-[11px] text-nexora-cyan hover:underline"
              >
                Tout voir
              </Link>
            </div>

            {loading ? (
              <p className="mt-4 text-sm text-nexora-muted">Chargement des missions...</p>
            ) : missions.length === 0 ? (
              <p className="mt-4 text-sm text-nexora-muted">
                Aucune mission enregistrée pour le moment.
              </p>
            ) : (
              <div className="mt-4 max-h-[420px] space-y-2.5 overflow-y-auto pr-1">
                {missions.map((mission) => {
                  const selected = mission.id === selectedMissionId;
                  return (
                    <div
                      key={mission.id}
                      className={`rounded-xl border p-3.5 transition ${
                        selected
                          ? "border-nexora-cyan/60 bg-nexora-panelSoft"
                          : "border-nexora-border bg-nexora-bg/50"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setSelectedMissionId(mission.id)}
                          className="min-w-0 text-left"
                        >
                          <p className="truncate text-sm font-medium text-white">{mission.title}</p>
                          <p className="mt-0.5 font-mono text-[11px] text-nexora-muted">
                            {mission.department_name} · {mission.assigned_agent_name} · statut :{" "}
                            {mission.status}
                          </p>
                        </button>
                        <Link
                          href={`/missions/${mission.id}`}
                          className="shrink-0 font-mono text-[10px] text-nexora-cyan hover:underline"
                        >
                          Ouvrir
                        </Link>
                      </div>

                      <div className="mt-3 flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => void handleApproveMission(mission)}
                          disabled={busyAction !== null}
                          className="inline-flex items-center gap-1 rounded-lg border border-nexora-violet/50 bg-nexora-violet/15 px-2.5 py-1 font-mono text-[11px] text-nexora-violet transition hover:bg-nexora-violet/25 disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3 w-3" />
                          Approuver
                        </button>
                        <button
                          type="button"
                          onClick={() => void handlePrepareMission(mission)}
                          disabled={busyAction !== null}
                          className="inline-flex items-center gap-1 rounded-lg border border-nexora-cyan/50 bg-nexora-cyan/15 px-2.5 py-1 font-mono text-[11px] text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50"
                        >
                          <Play className="h-3 w-3" />
                          Préparer
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmAction({ kind: "authorize", mission })}
                          disabled={busyAction !== null}
                          className="inline-flex items-center gap-1 rounded-lg border border-nexora-emerald/50 bg-nexora-emerald/15 px-2.5 py-1 font-mono text-[11px] text-nexora-emerald transition hover:bg-nexora-emerald/25 disabled:opacity-50"
                        >
                          <Unlock className="h-3 w-3" />
                          Autoriser
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmAction({ kind: "cancel-prep", mission })}
                          disabled={busyAction !== null}
                          className="inline-flex items-center gap-1 rounded-lg border border-nexora-pink/50 bg-nexora-pink/15 px-2.5 py-1 font-mono text-[11px] text-nexora-pink transition hover:bg-nexora-pink/25 disabled:opacity-50"
                        >
                          <XCircle className="h-3 w-3" />
                          Annuler prép.
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <section className="nexora-panel rounded-2xl p-5 xl:col-span-6">
            <div className="flex items-center gap-2">
              <PackageCheck className="h-4 w-4 text-nexora-emerald" />
              <h2 className="text-base font-semibold text-white">Registre des livrables</h2>
            </div>
            <p className="mt-1 text-xs text-nexora-muted">
              {selectedMission
                ? `Mission sélectionnée : ${selectedMission.title}`
                : "Sélectionnez une mission à gauche pour gérer ses livrables."}
            </p>

            {loadingDeliverables ? (
              <p className="mt-4 text-sm text-nexora-muted">Chargement des livrables...</p>
            ) : deliverables.length === 0 ? (
              <p className="mt-4 rounded-xl border border-dashed border-nexora-border p-4 text-xs text-nexora-muted">
                Aucun livrable enregistré pour cette mission.
              </p>
            ) : (
              <div className="mt-4 max-h-64 space-y-2.5 overflow-y-auto pr-1">
                {deliverables.map((item) => {
                  const statusMeta = DELIVERABLE_STATUS_LABELS[item.validation_status] ?? {
                    label: item.validation_status,
                    className: "border-nexora-border text-nexora-muted",
                  };
                  const storage = readStorageMeta(item.payload_json);
                  const syncMeta = storage
                    ? STORAGE_SYNC_LABELS[storage.sync_status] ?? {
                        label: storage.sync_status,
                        className: "border-nexora-border text-nexora-muted",
                      }
                    : null;
                  const canValidate =
                    item.validation_status === "pending" ||
                    item.validation_status === "pending_validation";
                  return (
                    <div
                      key={item.id}
                      className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="text-sm font-medium text-white">{item.title}</p>
                          <p className="mt-0.5 font-mono text-[10px] text-nexora-muted">
                            {item.deliverable_type} · {formatDate(item.created_at)}
                            {item.sha256_digest ? ` · sha256:${item.sha256_digest.slice(0, 10)}` : ""}
                            {storage?.size_bytes !== undefined
                              ? ` · ${formatBytes(storage.size_bytes)}`
                              : ""}
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {syncMeta ? (
                            <span
                              className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${syncMeta.className}`}
                            >
                              {syncMeta.label}
                            </span>
                          ) : null}
                          <span
                            className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${statusMeta.className}`}
                          >
                            {statusMeta.label}
                          </span>
                        </div>
                      </div>
                      {item.content_summary ? (
                        <p className="mt-2 text-xs text-nexora-muted">{item.content_summary}</p>
                      ) : null}
                      {storage ? (
                        <p className="mt-1.5 truncate font-mono text-[10px] text-nexora-muted">
                          NexoraDoc : {storage.relative_path}
                        </p>
                      ) : null}
                      {storage?.sync_error ? (
                        <p className="mt-1 text-[11px] text-nexora-pink">{storage.sync_error}</p>
                      ) : null}
                      <div className="mt-2.5 flex flex-wrap gap-2">
                        {canValidate ? (
                          <>
                            <button
                              type="button"
                              onClick={() => void handleValidateDeliverable(item.id, "validated")}
                              disabled={busyAction !== null}
                              className="rounded-lg border border-nexora-emerald/50 bg-nexora-emerald/15 px-2.5 py-1 font-mono text-[10px] text-nexora-emerald transition hover:bg-nexora-emerald/25 disabled:opacity-50"
                            >
                              Valider
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleValidateDeliverable(item.id, "rejected")}
                              disabled={busyAction !== null}
                              className="rounded-lg border border-nexora-pink/50 bg-nexora-pink/15 px-2.5 py-1 font-mono text-[10px] text-nexora-pink transition hover:bg-nexora-pink/25 disabled:opacity-50"
                            >
                              Rejeter
                            </button>
                          </>
                        ) : null}
                        {storage &&
                        storage.sync_status !== "synced" &&
                        storageStatus?.rclone_sync_enabled ? (
                          <button
                            type="button"
                            onClick={() => void handleSyncDeliverableDrive(item.id)}
                            disabled={busyAction !== null}
                            className="inline-flex items-center gap-1 rounded-lg border border-nexora-cyan/50 bg-nexora-cyan/15 px-2.5 py-1 font-mono text-[10px] text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50"
                          >
                            <CloudUpload className="h-3 w-3" />
                            Synchroniser Drive
                          </button>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {selectedMission ? (
              <div className="mt-4 space-y-3 border-t border-nexora-border/70 pt-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
                    Ajouter un livrable
                  </p>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => setDeliverableMode("drive")}
                      className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] transition ${
                        deliverableMode === "drive"
                          ? "border-nexora-cyan/60 bg-nexora-cyan/15 text-nexora-cyan"
                          : "border-nexora-border text-nexora-muted hover:text-white"
                      }`}
                    >
                      Déposer dans NexoraDoc
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeliverableMode("ref")}
                      className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] transition ${
                        deliverableMode === "ref"
                          ? "border-nexora-cyan/60 bg-nexora-cyan/15 text-nexora-cyan"
                          : "border-nexora-border text-nexora-muted hover:text-white"
                      }`}
                    >
                      Lien / référence
                    </button>
                  </div>
                </div>

                {deliverableMode === "drive" ? (
                  <form onSubmit={handleStoreDeliverableDrive} className="space-y-2.5">
                    <div className="grid gap-2.5 sm:grid-cols-3">
                      <input
                        type="text"
                        value={newTitle}
                        onChange={(e) => setNewTitle(e.target.value)}
                        placeholder="Titre du livrable"
                        required
                        className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white placeholder:text-nexora-muted/60 sm:col-span-2"
                      />
                      <select
                        value={newType}
                        onChange={(e) => setNewType(e.target.value)}
                        className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white"
                      >
                        <option value="document">Document</option>
                        <option value="report">Rapport</option>
                        <option value="analysis">Analyse</option>
                        <option value="file">Fichier</option>
                        <option value="structured_result">Résultat structuré</option>
                      </select>
                    </div>
                    <div className="grid gap-2.5 sm:grid-cols-2">
                      <input
                        type="text"
                        value={uploadFilename}
                        onChange={(e) => setUploadFilename(e.target.value)}
                        placeholder="Nom de fichier (ex. spec.md)"
                        className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white placeholder:text-nexora-muted/60"
                      />
                      <label className="flex cursor-pointer items-center justify-center rounded-xl border border-dashed border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-[11px] text-nexora-muted transition hover:border-nexora-cyan/60 hover:text-white">
                        <span className="truncate">
                          {uploadFile
                            ? `${uploadFile.name} (${formatBytes(uploadFile.size)})`
                            : "Choisir un fichier (max 1 Mo)"}
                        </span>
                        <input
                          type="file"
                          onChange={handleFileSelected}
                          className="sr-only"
                        />
                      </label>
                    </div>
                    {!uploadFile ? (
                      <textarea
                        value={uploadText}
                        onChange={(e) => setUploadText(e.target.value)}
                        rows={3}
                        placeholder="Ou saisissez directement le contenu Markdown / texte..."
                        className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 font-mono text-xs text-white placeholder:text-nexora-muted/60"
                      />
                    ) : null}
                    <input
                      type="text"
                      value={newSummary}
                      onChange={(e) => setNewSummary(e.target.value)}
                      placeholder="Résumé synthétique (optionnel)"
                      className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white placeholder:text-nexora-muted/60"
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="inline-flex items-center gap-2 text-xs text-nexora-muted">
                        <input
                          type="checkbox"
                          checked={syncNow}
                          onChange={(e) => setSyncNow(e.target.checked)}
                          disabled={!storageStatus?.rclone_sync_enabled}
                          className="rounded border-nexora-border"
                        />
                        Copier immédiatement vers Google Drive (rclone copyto)
                      </label>
                      <button
                        type="submit"
                        disabled={
                          creatingDeliverable || storageStatus?.backend !== "local_rclone"
                        }
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3.5 py-2 font-mono text-xs text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50"
                      >
                        <CloudUpload className="h-3.5 w-3.5" />
                        {creatingDeliverable ? "Dépôt..." : "Déposer"}
                      </button>
                    </div>
                  </form>
                ) : (
                  <form onSubmit={handleCreateDeliverable} className="space-y-2.5">
                    <div className="grid gap-2.5 sm:grid-cols-3">
                      <input
                        type="text"
                        value={newTitle}
                        onChange={(e) => setNewTitle(e.target.value)}
                        placeholder="Titre du livrable"
                        required
                        className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white placeholder:text-nexora-muted/60 sm:col-span-2"
                      />
                      <select
                        value={newType}
                        onChange={(e) => setNewType(e.target.value)}
                        className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white"
                      >
                        <option value="report">Rapport</option>
                        <option value="analysis">Analyse</option>
                        <option value="document">Document</option>
                        <option value="file">Fichier</option>
                        <option value="structured_result">Résultat structuré</option>
                        <option value="resource_ref">Référence</option>
                      </select>
                    </div>
                    <input
                      type="text"
                      value={newSummary}
                      onChange={(e) => setNewSummary(e.target.value)}
                      placeholder="Résumé synthétique (optionnel)"
                      className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white placeholder:text-nexora-muted/60"
                    />
                    <div className="flex flex-wrap gap-2">
                      <input
                        type="text"
                        value={newUri}
                        onChange={(e) => setNewUri(e.target.value)}
                        placeholder="URI ou lien Google Drive (optionnel)"
                        className="min-w-0 flex-1 rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-2 text-xs text-white placeholder:text-nexora-muted/60"
                      />
                      <button
                        type="submit"
                        disabled={creatingDeliverable}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-3.5 py-2 font-mono text-xs text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50"
                      >
                        <Plus className="h-3.5 w-3.5" />
                        {creatingDeliverable ? "Ajout..." : "Ajouter"}
                      </button>
                    </div>
                  </form>
                )}
              </div>
            ) : null}
          </section>
        </div>

        {/* Runtime Sessions */}
        <section className="nexora-panel rounded-2xl p-5">
          <h2 className="text-base font-semibold text-white">Sessions d&apos;exécution récentes</h2>
          {sessions.length === 0 ? (
            <p className="mt-3 text-sm text-nexora-muted">
              Aucune session enregistrée pour le moment.
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[680px] text-left text-xs">
                <thead>
                  <tr className="border-b border-nexora-border font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                    <th className="py-2 pr-3">Agent</th>
                    <th className="py-2 pr-3">Statut</th>
                    <th className="py-2 pr-3">Mode</th>
                    <th className="py-2 pr-3">Permissions</th>
                    <th className="py-2 pr-3">Tokens</th>
                    <th className="py-2 pr-3">Début</th>
                    <th className="py-2">Résumé / Erreur</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-nexora-border/50">
                  {sessions.map((session) => {
                    const meta = SESSION_STATUS_LABELS[session.status] ?? {
                      label: session.status,
                      className: "border-nexora-border text-nexora-muted",
                    };
                    return (
                      <tr key={session.id} className="align-top">
                        <td className="py-2.5 pr-3 font-mono text-white">{session.agent_slug}</td>
                        <td className="py-2.5 pr-3">
                          <span
                            className={`inline-flex rounded-full border px-2 py-0.5 font-mono text-[10px] ${meta.className}`}
                          >
                            {meta.label}
                          </span>
                        </td>
                        <td className="py-2.5 pr-3 text-nexora-muted">
                          {session.is_simulated ? "Simulation" : "Réel"}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-nexora-cyan">
                          {session.observed_permission_mode ?? session.tool_permission_mode}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-white">
                          {readTokenTotal(session.usage_stats).toLocaleString("fr-FR")}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-nexora-muted">
                          {formatDate(session.started_at ?? session.created_at)}
                        </td>
                        <td className="max-w-xs py-2.5 text-nexora-muted">
                          {session.error_message ? (
                            <span className="text-nexora-pink">{session.error_message}</span>
                          ) : (
                            session.result_summary || "—"
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Outbox DLQ */}
        <section className="nexora-panel rounded-2xl p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-white">
                File transactionnelle d&apos;événements
              </h2>
              <p className="mt-0.5 text-xs text-nexora-muted">
                Surveillez les événements en attente de diffusion et relancez manuellement les
                entrées en échec.
              </p>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setOutboxTab("failed")}
                className={`rounded-full border px-3 py-1 font-mono text-[11px] transition ${
                  outboxTab === "failed"
                    ? "border-nexora-pink/60 bg-nexora-pink/15 text-nexora-pink"
                    : "border-nexora-border text-nexora-muted hover:text-white"
                }`}
              >
                En échec ({failedEntries.length})
              </button>
              <button
                type="button"
                onClick={() => setOutboxTab("pending")}
                className={`rounded-full border px-3 py-1 font-mono text-[11px] transition ${
                  outboxTab === "pending"
                    ? "border-nexora-cyan/60 bg-nexora-cyan/15 text-nexora-cyan"
                    : "border-nexora-border text-nexora-muted hover:text-white"
                }`}
              >
                En attente ({pendingEntries.length})
              </button>
            </div>
          </div>

          {displayedOutbox.length === 0 ? (
            <p className="mt-4 text-sm text-nexora-muted">
              {outboxTab === "failed"
                ? "Aucun événement en échec. La file est saine."
                : "Aucun événement en attente."}
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-xs">
                <thead>
                  <tr className="border-b border-nexora-border font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                    <th className="py-2 pr-3">Séquence</th>
                    <th className="py-2 pr-3">Canal</th>
                    <th className="py-2 pr-3">Tentatives</th>
                    <th className="py-2 pr-3">Créé le</th>
                    <th className="py-2 pr-3">Dernière erreur</th>
                    <th className="py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-nexora-border/50">
                  {displayedOutbox.map((entry) => (
                    <tr key={entry.id}>
                      <td className="py-2.5 pr-3 font-mono text-white">#{entry.sequence_id}</td>
                      <td className="py-2.5 pr-3 font-mono text-nexora-cyan">{entry.channel}</td>
                      <td className="py-2.5 pr-3 font-mono text-nexora-muted">
                        {entry.attempts}/{entry.max_attempts}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-nexora-muted">
                        {formatDate(entry.created_at)}
                      </td>
                      <td className="max-w-xs py-2.5 pr-3 text-nexora-pink">
                        {entry.last_error ?? "—"}
                      </td>
                      <td className="py-2.5 text-right">
                        {entry.status === "failed" ? (
                          <button
                            type="button"
                            onClick={() => void handleRequeueOutbox(entry.id)}
                            disabled={busyAction !== null}
                            className="inline-flex items-center gap-1 rounded-lg border border-nexora-amber/50 bg-nexora-amber/15 px-2.5 py-1 font-mono text-[10px] text-nexora-amber transition hover:bg-nexora-amber/25 disabled:opacity-50"
                          >
                            <RotateCcw className="h-3 w-3" />
                            Remettre en file
                          </button>
                        ) : (
                          <span className="font-mono text-[10px] text-nexora-muted">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      <ConfirmDialog
        open={confirmAction !== null}
        title={
          confirmAction?.kind === "authorize"
            ? "Autoriser l'exécution réelle ?"
            : confirmAction?.kind === "cancel-prep"
              ? "Annuler la préparation ?"
              : "Lancer la réconciliation après redémarrage ?"
        }
        description={
          confirmAction?.kind === "authorize"
            ? `Vous allez autoriser l'exécution réelle de la mission « ${confirmAction.mission.title} ». Vérifiez que les compétences et livrables attendus sont validés.`
            : confirmAction?.kind === "cancel-prep"
              ? `La préparation en cours pour « ${confirmAction.mission.title} » sera interrompue et l'état repassera sous contrôle CEO.`
              : "Les sessions interrompues seront marquées en échec et les missions concernées seront placées en attente d'intervention CEO sans relance automatique."
        }
        confirmLabel={
          confirmAction?.kind === "authorize"
            ? "Autoriser"
            : confirmAction?.kind === "cancel-prep"
              ? "Annuler la préparation"
              : "Réconcilier"
        }
        destructive={confirmAction?.kind === "cancel-prep"}
        busy={busyAction !== null}
        onConfirm={() => void handleConfirmAction()}
        onCancel={() => setConfirmAction(null)}
      />
    </AppShell>
  );
}
