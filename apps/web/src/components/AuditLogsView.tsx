"use client";

import { Check, ChevronDown, Copy, FileSearch, Filter, RefreshCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { AuditLogListResponse, EventEnvelope } from "@/lib/types";

interface AuditLogsViewProps {
  userEmail: string;
}

function formatUtcTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return (
    new Intl.DateTimeFormat("fr-FR", {
      timeZone: "UTC",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }).format(date) + " UTC"
  );
}

const STATUS_LABEL: Record<string, string> = {
  success: "Succès",
  denied: "Refusé",
};

export function AuditLogsView({ userEmail }: AuditLogsViewProps) {
  const router = useRouter();
  const [data, setData] = useState<AuditLogListResponse | null>(null);
  const [page, setPage] = useState(1);
  const [actionFilter, setActionFilter] = useState("");
  const [debouncedActionFilter, setDebouncedActionFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const sseDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setPage(1);
      setDebouncedActionFilter(actionFilter);
    }, 300);
    return () => clearTimeout(timer);
  }, [actionFilter]);

  const loadLogs = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      const params = new URLSearchParams({ page: String(page), page_size: "15" });
      if (debouncedActionFilter.trim()) params.set("action", debouncedActionFilter.trim());
      if (statusFilter) params.set("status", statusFilter);

      try {
        const res = await apiRequest<AuditLogListResponse>(`/api/audit-logs?${params.toString()}`);
        setData(res);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        setError(err instanceof ApiError ? err.message : "Erreur lors du chargement des journaux.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [debouncedActionFilter, page, router, statusFilter],
  );

  useEffect(() => {
    void loadLogs(false);
    return () => {
      if (sseDebounceRef.current) clearTimeout(sseDebounceRef.current);
    };
  }, [loadLogs]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (event.type === "audit.created") {
        if (sseDebounceRef.current) clearTimeout(sseDebounceRef.current);
        sseDebounceRef.current = setTimeout(() => {
          void loadLogs(true);
        }, 300);
      }
    },
    [loadLogs],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function handleCopyDetails(id: string, details: Record<string, unknown>) {
    try {
      await navigator.clipboard.writeText(JSON.stringify(details, null, 2));
      setCopiedId(id);
      setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 1500);
    } catch {
      // Clipboard indisponible
    }
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Gouvernance &amp; Traçabilité
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <FileSearch className="h-5 w-5 text-nexora-cyan" />
              Journal d&apos;audit de sécurité
            </h1>
          </div>

          <button
            type="button"
            onClick={() => void loadLogs(false)}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-3.5 py-2 font-mono text-xs text-nexora-text hover:border-nexora-cyan/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Actualiser
          </button>
        </div>

        {/* Filtres */}
        <section className="nexora-panel flex flex-wrap items-end gap-3 rounded-2xl p-4">
          <div className="flex items-center gap-2 font-mono text-xs text-nexora-muted">
            <Filter className="h-4 w-4" />
            Filtres :
          </div>
          <div>
            <label
              htmlFor="audit-action"
              className="mb-1 block font-mono text-[11px] text-nexora-muted"
            >
              Action
            </label>
            <input
              id="audit-action"
              placeholder="ex : department.updated"
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 font-mono text-xs text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            />
          </div>
          <div>
            <label
              htmlFor="audit-status"
              className="mb-1 block font-mono text-[11px] text-nexora-muted"
            >
              Résultat
            </label>
            <select
              id="audit-status"
              value={statusFilter}
              onChange={(e) => {
                setPage(1);
                setStatusFilter(e.target.value);
              }}
              className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 font-mono text-xs text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <option value="">Tous</option>
              <option value="success">Succès</option>
              <option value="denied">Refusé</option>
            </select>
          </div>
        </section>

        {error ? (
          <div
            role="alert"
            className="rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink"
          >
            {error}
          </div>
        ) : null}

        <section className="nexora-panel overflow-x-auto rounded-2xl p-5">
          {loading && !data ? (
            <p className="font-mono text-sm text-nexora-muted">Chargement des entrées d&apos;audit...</p>
          ) : data && data.items.length === 0 ? (
            <p className="text-sm text-nexora-muted">Aucune entrée d&apos;audit ne correspond aux filtres.</p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-nexora-border font-mono uppercase text-nexora-muted">
                  <th className="py-2 pr-4">Date (UTC)</th>
                  <th className="py-2 pr-4">Action</th>
                  <th className="py-2 pr-4">Acteur</th>
                  <th className="py-2 pr-4">IP</th>
                  <th className="py-2 pr-4">Cible</th>
                  <th className="py-2 pr-4">Statut</th>
                  <th className="py-2 pr-4">Corrélation</th>
                  <th className="py-2 text-right">Détails</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-nexora-border/50 font-mono">
                {(data?.items ?? []).map((item) => {
                  const isExpanded = expandedId === item.id;
                  return (
                    <Fragment key={item.id}>
                      <tr className="align-top hover:bg-white/[0.02]">
                        <td className="whitespace-nowrap py-2.5 pr-4 text-nexora-muted">
                          {formatUtcTimestamp(item.created_at)}
                        </td>
                        <td className="py-2.5 pr-4 text-white">{item.action}</td>
                        <td className="py-2.5 pr-4 text-nexora-muted">
                          <span className="text-nexora-text">{item.actor_type}</span>
                          {item.actor_user_id ? (
                            <span
                              className="block text-[10px] text-nexora-muted"
                              title={item.actor_user_id}
                            >
                              #{item.actor_user_id.slice(0, 8)}
                            </span>
                          ) : null}
                        </td>
                        <td className="whitespace-nowrap py-2.5 pr-4 text-nexora-muted">
                          {item.ip_address ?? "—"}
                        </td>
                        <td className="py-2.5 pr-4 text-nexora-muted">
                          {item.target_type}
                          {item.target_id ? ` #${item.target_id.slice(0, 8)}` : ""}
                        </td>
                        <td className="py-2.5 pr-4">
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] ${
                              item.status === "denied"
                                ? "border-nexora-pink/50 text-nexora-pink"
                                : "border-nexora-emerald/50 text-nexora-emerald"
                            }`}
                          >
                            {STATUS_LABEL[item.status] ?? item.status}
                          </span>
                        </td>
                        <td className="py-2.5 pr-4 text-nexora-muted" title={item.correlation_id ?? undefined}>
                          {item.correlation_id ? item.correlation_id.slice(0, 10) : "—"}
                        </td>
                        <td className="py-2.5 text-right">
                          <button
                            type="button"
                            onClick={() => setExpandedId(isExpanded ? null : item.id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-nexora-border px-2 py-1 text-[10px] text-nexora-cyan hover:border-nexora-cyan/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                          >
                            {isExpanded ? "Masquer" : "Voir"}
                            <ChevronDown
                              className={`h-3 w-3 transition ${isExpanded ? "rotate-180" : ""}`}
                            />
                          </button>
                        </td>
                      </tr>
                      {isExpanded ? (
                        <tr className="bg-[#090d18]">
                          <td colSpan={8} className="p-3">
                            <div className="space-y-2 rounded-xl border border-nexora-border bg-nexora-bg/70 p-3">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="text-[11px] uppercase tracking-wider text-nexora-cyan">
                                  Métadonnées de l&apos;événement
                                </span>
                                <button
                                  type="button"
                                  onClick={() => void handleCopyDetails(item.id, item.details)}
                                  className="inline-flex items-center gap-1 rounded-lg border border-nexora-border px-2.5 py-1 text-[10px] text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                                >
                                  {copiedId === item.id ? (
                                    <>
                                      <Check className="h-3 w-3 text-nexora-emerald" />
                                      Copié
                                    </>
                                  ) : (
                                    <>
                                      <Copy className="h-3 w-3" />
                                      Copier
                                    </>
                                  )}
                                </button>
                              </div>
                              {Object.keys(item.details ?? {}).length === 0 ? (
                                <p className="text-xs text-nexora-muted">Aucun détail supplémentaire.</p>
                              ) : (
                                <pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-lg bg-[#050811] p-2.5 text-[11px] text-nexora-text">
                                  {JSON.stringify(item.details, null, 2)}
                                </pre>
                              )}
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          )}

          <div className="mt-4 flex items-center justify-between border-t border-nexora-border pt-3 font-mono text-xs text-nexora-muted">
            <span>
              Page {data?.page ?? 1} / {totalPages} ({data?.total ?? 0} entrées)
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded-lg border border-nexora-border px-3 py-1 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Précédent
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-lg border border-nexora-border px-3 py-1 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                Suivant
              </button>
            </div>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
