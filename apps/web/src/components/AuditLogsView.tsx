"use client";

import { FileSearch, Filter, RefreshCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { AuditLogListResponse, EventEnvelope } from "@/lib/types";

interface AuditLogsViewProps {
  userEmail: string;
}

export function AuditLogsView({ userEmail }: AuditLogsViewProps) {
  const router = useRouter();
  const [data, setData] = useState<AuditLogListResponse | null>(null);
  const [page, setPage] = useState(1);
  const [actionFilter, setActionFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ page: String(page), page_size: "15" });
    if (actionFilter.trim()) params.set("action", actionFilter.trim());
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
      setLoading(false);
    }
  }, [actionFilter, page, router, statusFilter]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (event.type === "audit.created") {
        void loadLogs();
      }
    },
    [loadLogs],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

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
            onClick={() => void loadLogs()}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-3.5 py-2 font-mono text-xs text-nexora-text hover:border-nexora-cyan/60"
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
            <label htmlFor="audit-action" className="mb-1 block font-mono text-[11px] text-nexora-muted">
              Action
            </label>
            <input
              id="audit-action"
              placeholder="ex: department.updated"
              value={actionFilter}
              onChange={(e) => {
                setPage(1);
                setActionFilter(e.target.value);
              }}
              className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 font-mono text-xs text-white focus:border-nexora-cyan focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="audit-status" className="mb-1 block font-mono text-[11px] text-nexora-muted">
              Résultat
            </label>
            <select
              id="audit-status"
              value={statusFilter}
              onChange={(e) => {
                setPage(1);
                setStatusFilter(e.target.value);
              }}
              className="rounded-xl border border-nexora-border bg-[#0d0e1f] px-3 py-1.5 font-mono text-xs text-white focus:border-nexora-cyan focus:outline-none"
            >
              <option value="">Tous</option>
              <option value="success">success</option>
              <option value="denied">denied</option>
            </select>
          </div>
        </section>

        {error ? (
          <div role="alert" className="rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink">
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
                  <th className="py-2 pr-4">Cible</th>
                  <th className="py-2 pr-4">Statut</th>
                  <th className="py-2 pr-4">Correlation ID</th>
                  <th className="py-2">Détails</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-nexora-border/50 font-mono">
                {(data?.items ?? []).map((item) => (
                  <tr key={item.id} className="align-top hover:bg-white/[0.02]">
                    <td className="whitespace-nowrap py-2.5 pr-4 text-nexora-muted">
                      {new Date(item.created_at).toLocaleString("fr-FR")}
                    </td>
                    <td className="py-2.5 pr-4 text-white">{item.action}</td>
                    <td className="py-2.5 pr-4 text-nexora-muted">
                      {item.target_type}
                      {item.target_id ? `:${item.target_id.slice(0, 14)}` : ""}
                    </td>
                    <td className="py-2.5 pr-4">
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] ${
                          item.status === "denied"
                            ? "border-nexora-pink/50 text-nexora-pink"
                            : "border-nexora-emerald/50 text-nexora-emerald"
                        }`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td className="py-2.5 pr-4 text-nexora-muted">
                      {item.correlation_id ? item.correlation_id.slice(0, 12) : "—"}
                    </td>
                    <td className="max-w-xs truncate py-2.5 text-nexora-muted">
                      {JSON.stringify(item.details)}
                    </td>
                  </tr>
                ))}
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
                className="rounded-lg border border-nexora-border px-3 py-1 disabled:opacity-40"
              >
                Précédent
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-lg border border-nexora-border px-3 py-1 disabled:opacity-40"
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
