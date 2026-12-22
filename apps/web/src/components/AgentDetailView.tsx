"use client";

import { ArrowLeft, CheckCircle2, Cpu, Lock, Save, ShieldAlert, ShieldCheck, Wrench } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { AgentSummary, EventEnvelope } from "@/lib/types";

interface AgentDetailViewProps {
  agentId: string;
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

function formatRuleKey(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/^\w/, (c) => c.toUpperCase());
}

function renderRuleValue(value: unknown): string {
  if (typeof value === "boolean") return value ? "Oui" : "Non";
  if (typeof value === "number" || typeof value === "string") return String(value);
  if (Array.isArray(value)) return value.map((v) => String(v)).join(", ") || "Aucun";
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${formatRuleKey(k)} : ${renderRuleValue(v)}`)
      .join(" · ");
  }
  return String(value);
}

export function AgentDetailView({ agentId, userEmail }: AgentDetailViewProps) {
  const router = useRouter();
  const [agent, setAgent] = useState<AgentSummary | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [roleTitle, setRoleTitle] = useState("");
  const [mission, setMission] = useState("");
  const [responsibilitiesText, setResponsibilitiesText] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadAgent = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const data = await apiRequest<AgentSummary>(`/api/agents/${agentId}`);
        setAgent(data);
        setDisplayName(data.display_name);
        setRoleTitle(data.role_title);
        setMission(data.mission);
        setResponsibilitiesText((data.responsibilities ?? []).join("\n"));
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        setError(err instanceof ApiError ? err.message : "Impossible de charger la fiche agent.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [agentId, router],
  );

  useEffect(() => {
    void loadAgent(false);
    return () => {
      if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
    };
  }, [loadAgent]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        (event.type === "agent.updated" || event.type === "agent.status_changed") &&
        event.aggregate_id === agentId
      ) {
        if (debounceTimerRef.current) clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = setTimeout(() => {
          void loadAgent(true);
        }, 300);
      }
    },
    [agentId, loadAgent],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (displayName.trim().length < 2 || roleTitle.trim().length < 2) {
      setError("Nom et titre du rôle requis (2 caractères minimum).");
      return;
    }
    if (mission.trim().length < 5) {
      setError("La mission doit contenir au moins 5 caractères.");
      return;
    }
    setConfirmOpen(true);
  }

  async function confirmSave() {
    setSaving(true);
    setError(null);
    setNotice(null);
    const parsedResp = responsibilitiesText
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);

    try {
      // CRITICAL: always send responsibilities even when empty so clearing persists!
      const payload: Record<string, unknown> = {
        display_name: displayName.trim(),
        role_title: roleTitle.trim(),
        mission: mission.trim(),
        responsibilities: parsedResp,
      };

      const updated = await apiRequest<AgentSummary>(`/api/agents/${agentId}`, {
        method: "PATCH",
        body: payload,
      });
      setAgent(updated);
      setResponsibilitiesText((updated.responsibilities ?? []).join("\n"));
      setConfirmOpen(false);
      setNotice("Fiche agent mise à jour, auditée et diffusée en temps réel.");
    } catch (err) {
      setConfirmOpen(false);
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

  const governanceEntries = agent ? Object.entries(agent.governance_rules ?? {}) : [];
  const routingEntries = agent ? Object.entries(agent.ai_routing ?? {}) : [];
  const rawAllowedTools =
    agent && Array.isArray((agent.governance_rules as Record<string, unknown> | undefined)?.allowed_tools)
      ? ((agent.governance_rules as Record<string, unknown>).allowed_tools as unknown[]).map(String)
      : agent && Array.isArray((agent.ai_routing as Record<string, unknown> | undefined)?.allowed_tools)
        ? ((agent.ai_routing as Record<string, unknown>).allowed_tools as unknown[]).map(String)
        : [];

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
              {agent?.display_name ?? "Fiche Agent"}
            </h1>
            <p className="font-mono text-xs text-nexora-muted">{agent?.role_title}</p>
          </div>

          {agent ? (
            <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
              <span className="rounded-full border border-nexora-border px-3 py-1 text-nexora-muted">
                {agent.is_lead ? "Responsable" : "Spécialiste"}
              </span>
              <span
                className={`rounded-full border px-3 py-1 ${
                  agent.is_enabled
                    ? "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald"
                    : "border-nexora-border text-nexora-muted"
                }`}
              >
                {agent.is_enabled
                  ? (AGENT_STATUS_LABELS[agent.status.toLowerCase()] ?? agent.status)
                  : "En réserve"}
              </span>
              {agent.is_executable ? (
                <span className="inline-flex items-center gap-1 rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-3 py-1 text-nexora-emerald">
                  <ShieldCheck className="h-3 w-3" />
                  Exécutable
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full border border-nexora-amber/40 bg-nexora-amber/10 px-3 py-1 text-nexora-amber">
                  <Lock className="h-3 w-3" />
                  Non exécutable
                </span>
              )}
            </div>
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

        {loading && !agent ? (
          <div className="nexora-panel rounded-2xl p-6 font-mono text-sm text-nexora-muted">
            Chargement de la fiche agent...
          </div>
        ) : agent ? (
          <div className="grid gap-6 lg:grid-cols-3">
            <form
              onSubmit={handleSubmit}
              className="nexora-panel space-y-4 rounded-2xl p-6 lg:col-span-2"
            >
              <h2 className="text-lg font-semibold text-white">Métadonnées autorisées</h2>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="agent-name"
                    className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted"
                  >
                    Nom affiché
                  </label>
                  <input
                    id="agent-name"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                </div>
                <div>
                  <label
                    htmlFor="agent-role"
                    className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted"
                  >
                    Intitulé du rôle
                  </label>
                  <input
                    id="agent-role"
                    value={roleTitle}
                    onChange={(e) => setRoleTitle(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                </div>
              </div>

              <div>
                <label
                  htmlFor="agent-mission"
                  className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted"
                >
                  Mission
                </label>
                <textarea
                  id="agent-mission"
                  rows={3}
                  value={mission}
                  onChange={(e) => setMission(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2.5 text-sm text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>

              <div>
                <label
                  htmlFor="agent-resp"
                  className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted"
                >
                  Responsabilités (une par ligne — laisser vide pour réinitialiser)
                </label>
                <textarea
                  id="agent-resp"
                  rows={6}
                  value={responsibilitiesText}
                  onChange={(e) => setResponsibilitiesText(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2.5 font-mono text-xs text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                />
              </div>

              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-2 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
              >
                <Save className="h-3.5 w-3.5" />
                Enregistrer les métadonnées
              </button>
            </form>

            <div className="space-y-4">
              <div className="nexora-panel space-y-3 rounded-2xl p-5">
                <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  Rattachement hiérarchique
                </h2>
                <p className="text-sm text-white">
                  Département :{" "}
                  <Link
                    href={`/departments/${agent.department_id}`}
                    className="font-medium hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                    style={{ color: agent.department_color }}
                  >
                    {agent.department_name}
                  </Link>
                </p>
                <p className="text-sm text-nexora-muted">
                  Supérieur hiérarchique :{" "}
                  <span className="font-mono text-white">
                    {agent.reports_to_slug?.toUpperCase() ?? "CEO"}
                  </span>
                </p>
              </div>

              {routingEntries.length > 0 ? (
                <div className="nexora-panel space-y-3 rounded-2xl p-5">
                  <div className="flex items-center gap-2">
                    <Cpu className="h-4 w-4 text-nexora-cyan" />
                    <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-cyan">
                      Routage IA
                    </h2>
                  </div>
                  <dl className="space-y-2 text-xs">
                    {routingEntries.map(([key, val]) => (
                      <div
                        key={key}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-nexora-border/70 bg-nexora-bg/60 px-3 py-1.5"
                      >
                        <dt className="font-mono text-[11px] text-nexora-muted">
                          {formatRuleKey(key)}
                        </dt>
                        <dd className="font-mono text-[11px] text-white">
                          {renderRuleValue(val)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ) : null}

              {rawAllowedTools.length > 0 ? (
                <div className="nexora-panel space-y-2.5 rounded-2xl p-5">
                  <div className="flex items-center gap-2">
                    <Wrench className="h-4 w-4 text-nexora-violet" />
                    <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-violet">
                      Outils autorisés
                    </h2>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {rawAllowedTools.map((tool) => (
                      <span
                        key={tool}
                        className="rounded-full border border-nexora-violet/40 bg-nexora-violet/10 px-2.5 py-0.5 font-mono text-[11px] text-nexora-violet"
                      >
                        {tool}
                      </span>
                    ))}
                  </div>
                </div>
              ) : null}

              <div className="nexora-panel space-y-3 rounded-2xl p-5">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-nexora-amber" />
                  <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-amber">
                    Exclusions &amp; Gouvernance (verrouillées)
                  </h2>
                </div>

                <div>
                  <p className="font-mono text-[11px] uppercase text-nexora-muted">Exclusions</p>
                  {agent.exclusions.length === 0 ? (
                    <p className="mt-1 text-xs text-nexora-muted">
                      Aucune exclusion spécifique enregistrée.
                    </p>
                  ) : (
                    <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-nexora-text">
                      {agent.exclusions.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  )}
                </div>

                <div>
                  <p className="font-mono text-[11px] uppercase text-nexora-muted">
                    Règles de gouvernance
                  </p>
                  {governanceEntries.length === 0 ? (
                    <p className="mt-1 text-xs text-nexora-muted">
                      Aucune règle spécifique enregistrée.
                    </p>
                  ) : (
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {governanceEntries.map(([key, val]) => (
                        <div
                          key={key}
                          className="rounded-lg border border-nexora-border bg-nexora-bg/70 px-2.5 py-1.5 text-xs"
                        >
                          <span className="font-mono text-[10px] text-nexora-muted">
                            {formatRuleKey(key)} :{" "}
                          </span>
                          <span
                            className={`font-mono text-[11px] ${
                              val === true
                                ? "text-nexora-emerald"
                                : val === false
                                  ? "text-nexora-amber"
                                  : "text-white"
                            }`}
                          >
                            {renderRuleValue(val)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Confirmer la mise à jour de la fiche agent"
        description="Seules les métadonnées autorisées sont modifiables. Le statut d'exécution et les règles de gouvernance restent protégés côté serveur."
        confirmLabel="Enregistrer"
        busy={saving}
        onConfirm={() => void confirmSave()}
        onCancel={() => setConfirmOpen(false)}
      />
    </AppShell>
  );
}
