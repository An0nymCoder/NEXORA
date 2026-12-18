"use client";

import { ArrowLeft, CheckCircle2, Lock, Save, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { AgentSummary, EventEnvelope } from "@/lib/types";

interface AgentDetailViewProps {
  agentId: string;
  userEmail: string;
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

  const loadAgent = useCallback(async () => {
    setLoading(true);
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
      setLoading(false);
    }
  }, [agentId, router]);

  useEffect(() => {
    void loadAgent();
  }, [loadAgent]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (
        (event.type === "agent.updated" || event.type === "agent.status_changed") &&
        event.aggregate_id === agentId
      ) {
        void loadAgent();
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
      const payload: Record<string, unknown> = {
        display_name: displayName.trim(),
        role_title: roleTitle.trim(),
        mission: mission.trim(),
      };
      if (parsedResp.length > 0) {
        payload.responsibilities = parsedResp;
      }

      const updated = await apiRequest<AgentSummary>(`/api/agents/${agentId}`, {
        method: "PATCH",
        body: payload,
      });
      setAgent(updated);
      setConfirmOpen(false);
      setNotice("Fiche agent mise à jour, auditée et diffusée via SSE.");
    } catch (err) {
      setConfirmOpen(false);
      setError(err instanceof ApiError ? err.message : "Échec de la mise à jour.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Link
              href="/organization"
              className="inline-flex items-center gap-1.5 font-mono text-xs text-nexora-muted hover:text-white"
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
                Phase {agent.phase}
              </span>
              <span className="rounded-full border border-nexora-border px-3 py-1 text-nexora-cyan">
                Statut : {agent.status}
              </span>
              <span className="inline-flex items-center gap-1 rounded-full border border-nexora-amber/40 bg-nexora-amber/10 px-3 py-1 text-nexora-amber">
                <Lock className="h-3 w-3" />
                {agent.is_executable ? "Exécutable" : "Non exécutable"}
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

        {loading && !agent ? (
          <div className="nexora-panel rounded-2xl p-6 font-mono text-sm text-nexora-muted">
            Chargement de la fiche agent...
          </div>
        ) : agent ? (
          <div className="grid gap-6 lg:grid-cols-3">
            <form onSubmit={handleSubmit} className="nexora-panel space-y-4 rounded-2xl p-6 lg:col-span-2">
              <h2 className="text-lg font-semibold text-white">Métadonnées autorisées</h2>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="agent-name" className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted">
                    Nom affiché
                  </label>
                  <input
                    id="agent-name"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2 text-sm text-white focus:border-nexora-cyan focus:outline-none"
                  />
                </div>
                <div>
                  <label htmlFor="agent-role" className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted">
                    Intitulé du rôle
                  </label>
                  <input
                    id="agent-role"
                    value={roleTitle}
                    onChange={(e) => setRoleTitle(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2 text-sm text-white focus:border-nexora-cyan focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="agent-mission" className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted">
                  Mission
                </label>
                <textarea
                  id="agent-mission"
                  rows={3}
                  value={mission}
                  onChange={(e) => setMission(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2.5 text-sm text-white focus:border-nexora-cyan focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="agent-resp" className="mb-1.5 block font-mono text-xs uppercase text-nexora-muted">
                  Responsabilités (une par ligne)
                </label>
                <textarea
                  id="agent-resp"
                  rows={6}
                  value={responsibilitiesText}
                  onChange={(e) => setResponsibilitiesText(e.target.value)}
                  className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] px-3.5 py-2.5 font-mono text-xs text-white focus:border-nexora-cyan focus:outline-none"
                />
              </div>

              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-2 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25"
              >
                <Save className="h-3.5 w-3.5" />
                Enregistrer les métadonnées
              </button>
            </form>

            <div className="space-y-4">
              <div className="nexora-panel rounded-2xl p-5 space-y-3">
                <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
                  Rattachement hiérarchique
                </h2>
                <p className="text-sm text-white">
                  Département :{" "}
                  <Link
                    href={`/departments/${agent.department_id}`}
                    className="font-medium hover:underline"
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

              <div className="nexora-panel rounded-2xl p-5 space-y-3">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 text-nexora-amber" />
                  <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-amber">
                    Exclusions &amp; Gouvernance (verrouillées)
                  </h2>
                </div>

                <div>
                  <p className="font-mono text-[11px] uppercase text-nexora-muted">Exclusions</p>
                  {agent.exclusions.length === 0 ? (
                    <p className="mt-1 text-xs text-nexora-muted">Aucune exclusion spécifique enregistrée.</p>
                  ) : (
                    <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-nexora-text">
                      {agent.exclusions.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  )}
                </div>

                <div>
                  <p className="font-mono text-[11px] uppercase text-nexora-muted">Règles de gouvernance</p>
                  <pre className="mt-1.5 overflow-x-auto rounded-xl border border-nexora-border bg-nexora-bg p-3 font-mono text-[11px] text-nexora-muted">
                    {JSON.stringify(agent.governance_rules, null, 2)}
                  </pre>
                </div>
              </div>
            </div>
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Confirmer la mise à jour de la fiche agent"
        description="Seules les métadonnées autorisées sont modifiables. Le statut, l'activation Phase 2 et les règles de gouvernance restent verrouillés côté serveur."
        confirmLabel="Enregistrer"
        busy={saving}
        onConfirm={() => void confirmSave()}
        onCancel={() => setConfirmOpen(false)}
      />
    </AppShell>
  );
}
