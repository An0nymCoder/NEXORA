"use client";

import {
  AlertCircle,
  Coins,
  Cpu,
  Lock,
  RefreshCw,
  ShieldCheck,
  Unlock,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { AwaLlmStatusResponse, RuntimeSessionSummary } from "@/lib/types";

interface FinOpsViewProps {
  userEmail: string;
}

const COST_STATUS_LABELS: Record<string, { label: string; className: string }> = {
  no_usage: { label: "Aucune consommation", className: "border-nexora-border text-nexora-muted" },
  local_free: {
    label: "Local / sans coût API",
    className: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  },
  known: {
    label: "Coût connu",
    className: "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan",
  },
  estimated: {
    label: "Coût estimé",
    className: "border-nexora-violet/50 bg-nexora-violet/10 text-nexora-violet",
  },
  partial: {
    label: "Coût partiel",
    className: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  },
  unavailable: {
    label: "Coût indisponible",
    className: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  },
};

function asNum(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function barColor(pct: number): string {
  if (pct >= 90) return "bg-nexora-pink";
  if (pct >= 70) return "bg-nexora-amber";
  return "bg-nexora-cyan";
}

function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined) return "Indisponible";
  return `$${value.toFixed(4)}`;
}

export function FinOpsView({ userEmail }: FinOpsViewProps) {
  const [llmStatus, setLlmStatus] = useState<AwaLlmStatusResponse | null>(null);
  const [sessions, setSessions] = useState<RuntimeSessionSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    const [statusRes, sessionsRes] = await Promise.allSettled([
      apiRequest<AwaLlmStatusResponse>("/api/awa/llm/status"),
      apiRequest<RuntimeSessionSummary[]>("/api/runtime/sessions?limit=50"),
    ]);

    if (statusRes.status === "fulfilled") {
      setLlmStatus(statusRes.value);
    } else {
      setErrorMsg(
        statusRes.reason instanceof ApiError
          ? statusRes.reason.message
          : "Impossible de récupérer les données budgétaires IA.",
      );
    }

    if (sessionsRes.status === "fulfilled") {
      setSessions(sessionsRes.value);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const { status: liveStatus, reconnect: reconnectLive } = useNexoraEvents({
    enabled: true,
    debounceMs: 500,
    onEvent: (event) => {
      if (event.type.startsWith("awa.") || event.type.startsWith("runtime.")) {
        void loadData();
      }
    },
  });

  const sessionTokenBreakdown = useMemo(() => {
    return sessions.reduce(
      (acc, session) => {
        const stats = session.usage_stats ?? {};
        acc.input += asNum(stats.input_tokens);
        acc.output += asNum(stats.output_tokens);
        acc.thinking += asNum(stats.thinking_tokens);
        acc.cacheRead += asNum(stats.cache_read_tokens);
        acc.total += asNum(stats.total_tokens);
        return acc;
      },
      { input: 0, output: 0, thinking: 0, cacheRead: 0, total: 0 },
    );
  }, [sessions]);

  const usage = llmStatus?.monthly_usage;
  const inputTokens = usage?.input_tokens ?? sessionTokenBreakdown.input;
  const outputTokens = usage?.output_tokens ?? sessionTokenBreakdown.output;
  const thinkingTokens = sessionTokenBreakdown.thinking;
  const cacheReadTokens = sessionTokenBreakdown.cacheRead;
  const totalTokens = usage?.total_tokens ?? sessionTokenBreakdown.total;
  const reservedTokens = usage?.reserved_tokens ?? 0;
  const reservedUsd = usage?.reserved_usd ?? 0;
  const unknownCostCalls = usage?.unknown_cost_calls ?? 0;
  const callsCount = usage?.calls_count ?? 0;
  const estimatedCostUsd = usage?.estimated_cost_usd;

  const tokenLimit = llmStatus?.monthly_token_limit ?? 0;
  const usdLimit = llmStatus?.monthly_budget_usd ?? 0;

  const tokenPct =
    tokenLimit > 0 ? Math.min(100, Math.round(((totalTokens + reservedTokens) / tokenLimit) * 100)) : 0;
  const usdPct =
    usdLimit > 0 && typeof estimatedCostUsd === "number"
      ? Math.min(100, Math.round(((estimatedCostUsd + reservedUsd) / usdLimit) * 100))
      : 0;

  const costStatusMeta =
    COST_STATUS_LABELS[usage?.cost_status ?? "no_usage"] ?? COST_STATUS_LABELS.no_usage;

  const distributionTotal = Math.max(1, inputTokens + outputTokens + thinkingTokens + cacheReadTokens);

  const protectionLabel = (() => {
    const mode = llmStatus?.budget_protection ?? "disabled";
    if (mode === "usd+tokens") return "Double plafond (USD + Tokens)";
    if (mode === "usd") return "Plafond mensuel USD actif";
    if (mode === "tokens") return "Plafond mensuel Tokens actif";
    return "Désactivée (aucun plafond actif)";
  })();

  return (
    <AppShell userEmail={userEmail} sseStatus={liveStatus} onReconnectSse={reconnectLive}>
      <div className="space-y-6">
        {/* Header */}
        <section className="nexora-panel rounded-2xl p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <Coins className="h-5 w-5 text-nexora-amber" />
                <h1 className="text-xl font-semibold text-white">Budget &amp; FinOps IA</h1>
                {usage?.period_month ? (
                  <span className="rounded-full border border-nexora-border bg-nexora-bg/60 px-2.5 py-0.5 font-mono text-[11px] text-nexora-muted">
                    Période : {usage.period_month}
                  </span>
                ) : null}
              </div>
              <p className="mt-1.5 max-w-3xl text-sm text-nexora-muted">
                Suivez en temps réel la consommation de tokens, les coûts estimés, les appels non
                tarifés et les garde-fous budgétaires de vos modèles IA.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void loadData()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border bg-nexora-panel px-3.5 py-2 font-mono text-xs text-nexora-muted transition hover:border-nexora-cyan/50 hover:text-white disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Actualiser
            </button>
          </div>
        </section>

        {errorMsg ? (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-4 py-3 text-sm text-nexora-pink"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        ) : null}

        {/* KPI row */}
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="nexora-panel rounded-2xl p-4">
            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              Coût mensuel estimé
            </p>
            <p className="mt-2 font-mono text-2xl font-bold text-white">
              {formatUsd(estimatedCostUsd)}
            </p>
            <span
              className={`mt-2 inline-flex rounded-full border px-2 py-0.5 font-mono text-[10px] ${costStatusMeta.className}`}
            >
              {costStatusMeta.label}
            </span>
          </div>
          <div className="nexora-panel rounded-2xl p-4">
            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              Tokens consommés
            </p>
            <p className="mt-2 font-mono text-2xl font-bold text-nexora-cyan">
              {totalTokens.toLocaleString("fr-FR")}
            </p>
            <p className="mt-1 text-xs text-nexora-muted">
              Réservés : {reservedTokens.toLocaleString("fr-FR")}
            </p>
          </div>
          <div className="nexora-panel rounded-2xl p-4">
            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              Appels IA du mois
            </p>
            <p className="mt-2 font-mono text-2xl font-bold text-white">
              {callsCount.toLocaleString("fr-FR")}
            </p>
            <p className="mt-1 text-xs text-nexora-muted">
              Coût inconnu :{" "}
              <span className={unknownCostCalls > 0 ? "text-nexora-amber" : "text-nexora-emerald"}>
                {unknownCostCalls}
              </span>
            </p>
          </div>
          <div className="nexora-panel rounded-2xl p-4">
            <p className="font-mono text-[11px] uppercase tracking-wider text-nexora-muted">
              Verrou fournisseur
            </p>
            <div className="mt-2 flex items-center gap-2">
              {llmStatus?.client_override_allowed ? (
                <Unlock className="h-5 w-5 text-nexora-amber" />
              ) : (
                <Lock className="h-5 w-5 text-nexora-emerald" />
              )}
              <span className="font-mono text-sm font-semibold text-white">
                {llmStatus?.client_override_allowed ? "Modifiable client" : "Verrouillé serveur"}
              </span>
            </div>
            <p className="mt-1 text-xs text-nexora-muted">
              {llmStatus ? `${llmStatus.provider} · ${llmStatus.model}` : "—"}
            </p>
          </div>
        </section>

        {/* Budget Caps Progress Bars */}
        <section className="grid gap-6 lg:grid-cols-2">
          <div className="nexora-panel rounded-2xl p-5 space-y-5">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-nexora-emerald" />
              <h2 className="text-base font-semibold text-white">Plafonds budgétaires actifs</h2>
            </div>

            <div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-nexora-muted">Enveloppe mensuelle USD</span>
                <span className="font-mono text-white">
                  {usdLimit > 0
                    ? `${formatUsd(estimatedCostUsd)} / $${usdLimit.toFixed(2)}`
                    : "Sans plafond USD"}
                </span>
              </div>
              <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-nexora-bg">
                <div
                  className={`h-full rounded-full transition-all ${barColor(usdPct)}`}
                  style={{ width: `${usdLimit > 0 ? usdPct : 0}%` }}
                />
              </div>
              <p className="mt-1.5 font-mono text-[11px] text-nexora-muted">
                Réservations en cours : {formatUsd(reservedUsd)}
                {usdLimit > 0 ? ` · ${usdPct}% consommé` : ""}
              </p>
            </div>

            <div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-nexora-muted">Enveloppe mensuelle Tokens</span>
                <span className="font-mono text-white">
                  {tokenLimit > 0
                    ? `${(totalTokens + reservedTokens).toLocaleString("fr-FR")} / ${tokenLimit.toLocaleString("fr-FR")}`
                    : "Sans plafond Tokens"}
                </span>
              </div>
              <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-nexora-bg">
                <div
                  className={`h-full rounded-full transition-all ${barColor(tokenPct)}`}
                  style={{ width: `${tokenLimit > 0 ? tokenPct : 0}%` }}
                />
              </div>
              <p className="mt-1.5 font-mono text-[11px] text-nexora-muted">
                Protection active : {protectionLabel}
              </p>
            </div>
          </div>

          {/* Token Breakdown */}
          <div className="nexora-panel rounded-2xl p-5 space-y-4">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-nexora-violet" />
              <h2 className="text-base font-semibold text-white">Répartition des tokens</h2>
            </div>

            {[
              { label: "Tokens d'entrée (input)", value: inputTokens, color: "bg-nexora-cyan" },
              { label: "Tokens de sortie (output)", value: outputTokens, color: "bg-nexora-violet" },
              {
                label: "Tokens de raisonnement (sessions)",
                value: thinkingTokens,
                color: "bg-nexora-amber",
              },
              {
                label: "Lecture de cache (sessions)",
                value: cacheReadTokens,
                color: "bg-nexora-emerald",
              },
            ].map((row) => {
              const pct = Math.round((row.value / distributionTotal) * 100);
              return (
                <div key={row.label}>
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-nexora-muted">{row.label}</span>
                    <span className="font-mono text-white">
                      {row.value.toLocaleString("fr-FR")} ({pct}%)
                    </span>
                  </div>
                  <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-nexora-bg">
                    <div
                      className={`h-full rounded-full ${row.color}`}
                      style={{ width: `${Math.min(100, pct)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Active configuration & guardrails explanation */}
        <section className="grid gap-6 lg:grid-cols-2">
          <div className="nexora-panel rounded-2xl p-5">
            <h2 className="text-base font-semibold text-white">Configuration modèle active</h2>
            <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
              <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                  Fournisseur
                </dt>
                <dd className="mt-1 font-mono text-white">{llmStatus?.provider ?? "—"}</dd>
              </div>
              <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                  Modèle
                </dt>
                <dd className="mt-1 font-mono text-nexora-cyan">{llmStatus?.model ?? "—"}</dd>
              </div>
              <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                  Niveau d&apos;effort
                </dt>
                <dd className="mt-1 font-mono text-white">{llmStatus?.effort ?? "—"}</dd>
              </div>
              <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                  Planification / Runtime
                </dt>
                <dd className="mt-1 font-mono text-white">
                  {llmStatus
                    ? `${llmStatus.planning_llm_enabled ? "Activée" : "Désactivée"} / ${llmStatus.mission_runtime_enabled ? "Activé" : "Verrouillé"}`
                    : "—"}
                </dd>
              </div>
              <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                  Timeout / Tentatives
                </dt>
                <dd className="mt-1 font-mono text-white">
                  {llmStatus ? `${llmStatus.timeout_seconds} s · ${llmStatus.retry_attempts} max` : "—"}
                </dd>
              </div>
              <div className="rounded-xl border border-nexora-border/70 bg-nexora-bg/60 p-3">
                <dt className="font-mono text-[10px] uppercase tracking-wider text-nexora-muted">
                  Tours max par échange
                </dt>
                <dd className="mt-1 font-mono text-white">
                  {llmStatus?.max_conversation_turns ?? "—"}
                </dd>
              </div>
            </dl>
          </div>

          <div className="nexora-panel rounded-2xl p-5 space-y-3">
            <h2 className="text-base font-semibold text-white">
              Garde-fous budgétaires &amp; transparence
            </h2>
            <ul className="space-y-2.5 text-sm text-nexora-muted">
              <li className="rounded-xl border border-nexora-border/60 bg-nexora-bg/50 p-3">
                <strong className="text-white">Aucune estimation trompeuse :</strong> lorsqu&apos;un
                fournisseur ne retourne pas de tarif exact, le coût reste affiché{" "}
                <span className="font-mono text-nexora-pink">Indisponible</span> et n&apos;est
                jamais assimilé à 0&nbsp;$.
              </li>
              <li className="rounded-xl border border-nexora-border/60 bg-nexora-bg/50 p-3">
                <strong className="text-white">Réservation préalable :</strong> chaque appel réserve
                un quota avant exécution afin d&apos;éviter tout dépassement simultané des plafonds
                mensuels.
              </li>
              <li className="rounded-xl border border-nexora-border/60 bg-nexora-bg/50 p-3">
                <strong className="text-white">Gouvernance serveur :</strong> le choix du modèle et
                les plafonds sont imposés côté serveur tant que le verrou fournisseur reste actif.
              </li>
            </ul>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
