"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Download,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useNexoraEvents } from "@/hooks/useNexoraEvents";
import { ApiError, apiRequest } from "@/lib/api-client";
import type {
  EventEnvelope,
  SkillDetailResponse,
  SkillDiscoveryResponse,
  SkillImportResponse,
  SkillListResponse,
  SkillSummary,
} from "@/lib/types";

interface SkillsManagerViewProps {
  userEmail: string;
}

const STATUS_BADGE: Record<string, string> = {
  DISCOVERED: "border-nexora-border bg-nexora-bg/60 text-nexora-muted",
  QUARANTINED: "border-nexora-amber/50 bg-nexora-amber/10 text-nexora-amber",
  PENDING_REVIEW: "border-nexora-cyan/50 bg-nexora-cyan/10 text-nexora-cyan",
  APPROVED: "border-nexora-emerald/50 bg-nexora-emerald/10 text-nexora-emerald",
  REJECTED: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  DISABLED: "border-nexora-border bg-nexora-bg/80 text-nexora-muted",
};

const RISK_BADGE: Record<string, string> = {
  low: "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald",
  medium: "border-nexora-amber/40 bg-nexora-amber/10 text-nexora-amber",
  high: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  critical: "border-red-500/60 bg-red-500/15 text-red-300",
};

type PendingAction = {
  skillId: string;
  action: "approve" | "reject" | "disable" | "reactivate";
  label: string;
  destructive?: boolean;
};

export function SkillsManagerView({ userEmail }: SkillsManagerViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const [listData, setListData] = useState<SkillListResponse | null>(null);
  const [discovery, setDiscovery] = useState<SkillDiscoveryResponse | null>(null);
  const [selectedSkillId, setSelectedSkillId] = useState<string | null>(null);
  const [detail, setDetail] = useState<SkillDetailResponse | null>(null);

  const [statusFilter, setStatusFilter] = useState("");
  const [domainFilter, setDomainFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [search, setSearch] = useState("");
  const [reasonInput, setReasonInput] = useState("Vérification statique et gouvernance CEO validée.");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirmImportOpen, setConfirmImportOpen] = useState(false);
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSkills = useCallback(async () => {
    setLoading(true);
    setError(null);
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (domainFilter) params.set("domain", domainFilter);
    if (riskFilter) params.set("risk_level", riskFilter);
    if (search.trim()) params.set("search", search.trim());

    try {
      const qs = params.toString();
      const res = await apiRequest<SkillListResponse>(qs ? `/api/skills?${qs}` : "/api/skills");
      setListData(res);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Erreur de chargement du catalogue skills.");
    } finally {
      setLoading(false);
    }
  }, [domainFilter, riskFilter, search, statusFilter]);

  const loadDetail = useCallback(
    async (skillId: string) => {
      try {
        const res = await apiRequest<SkillDetailResponse>(`/api/skills/${skillId}`);
        setDetail(res);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Impossible de charger le skill.");
      }
    },
    [],
  );

  useEffect(() => {
    void loadSkills();
  }, [loadSkills]);

  useEffect(() => {
    if (selectedSkillId) {
      void loadDetail(selectedSkillId);
    }
  }, [loadDetail, selectedSkillId]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (event.type.startsWith("skill.")) {
        void loadSkills();
        if (selectedSkillId && event.aggregate_id === selectedSkillId) {
          void loadDetail(selectedSkillId);
        }
      }
    },
    [loadDetail, loadSkills, selectedSkillId],
  );

  const { status: sseStatus, reconnect } = useNexoraEvents({
    enabled: true,
    onEvent: handleEvent,
  });

  async function handleDiscover() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<SkillDiscoveryResponse>("/api/skills/discover", {
        method: "POST",
      });
      setDiscovery(res);
      setNotice(
        `${res.discovered_count} skills autorisés (_agy) découverts (exclusions respectées : ${res.excluded_patterns.join(", ")}).`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Échec de la découverte.");
    } finally {
      setBusy(false);
    }
  }

  async function handleImportAll() {
    setConfirmImportOpen(false);
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<SkillImportResponse>("/api/skills/import", {
        method: "POST",
        body: { auto_analyze: true },
      });
      setNotice(
        `Import terminé : ${res.imported_count} importés en quarantaine/revue, ${res.updated_count} mis à jour, ${res.rejected_count} rejetés.`,
      );
      await loadSkills();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Échec de l'importation.");
    } finally {
      setBusy(false);
    }
  }

  async function handleAnalyze(skillId: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<SkillDetailResponse>(`/api/skills/${skillId}/analyze`, {
        method: "POST",
      });
      setDetail(updated);
      setNotice(`Analyse statique recalculée pour ${updated.skill.slug}.`);
      await loadSkills();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Analyse statique impossible.");
    } finally {
      setBusy(false);
    }
  }

  async function executeSkillAction() {
    if (!pendingAction) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<SkillDetailResponse>(
        `/api/skills/${pendingAction.skillId}/${pendingAction.action}`,
        {
          method: "POST",
          body: { reason: reasonInput.trim() || "Décision CEO" },
        },
      );
      setDetail(updated);
      setNotice(`Statut mis à jour : ${updated.skill.slug} -> ${updated.skill.status}.`);
      await loadSkills();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Transition refusée.");
    } finally {
      setPendingAction(null);
      setBusy(false);
    }
  }

  const counts = listData?.counts_by_status ?? {};

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Phase 4.2 · Skill Manager &amp; Quarantaine
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <ShieldCheck className="h-5 w-5 text-nexora-emerald" />
              Catalogue gouverné des Skills
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Les skills sont analysés statiquement comme instructions non fiables. Aucun script n&apos;est exécuté et aucun skill n&apos;est approuvé par défaut.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleDiscover()}
              className="inline-flex items-center gap-2 rounded-xl border border-nexora-cyan/50 bg-nexora-panelSoft px-4 py-2 font-mono text-xs text-nexora-cyan transition hover:bg-nexora-cyan/10 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Découvrir (Allowlist 77)
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirmImportOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl border border-nexora-violet bg-nexora-violet/20 px-4 py-2 font-mono text-xs text-white transition hover:bg-nexora-violet/35 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" />
              Importer en quarantaine
            </button>
          </div>
        </div>

        {/* KPIs réels */}
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {[
            { label: "Total importés", value: listData?.total ?? 0, tone: "text-white" },
            { label: "Quarantaine", value: counts.QUARANTINED ?? 0, tone: "text-nexora-amber" },
            { label: "En validation CEO", value: counts.PENDING_REVIEW ?? 0, tone: "text-nexora-cyan" },
            { label: "Approuvés (CEO)", value: counts.APPROVED ?? 0, tone: "text-nexora-emerald" },
            {
              label: "Rejetés / Désactivés",
              value: (counts.REJECTED ?? 0) + (counts.DISABLED ?? 0),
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
          <div className="rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-4 py-3 text-sm text-nexora-pink">
            {error}
          </div>
        ) : null}
        {notice ? (
          <div className="rounded-xl border border-nexora-emerald/40 bg-nexora-emerald/10 px-4 py-3 text-sm text-nexora-emerald">
            {notice}
          </div>
        ) : null}

        {discovery ? (
          <section className="nexora-panel rounded-2xl p-4 text-xs">
            <p className="font-mono uppercase tracking-wider text-nexora-cyan">
              Dernière découverte lecture seule
            </p>
            <p className="mt-1 text-nexora-text">
              Source : <span className="font-mono">{discovery.external_root}</span> —{" "}
              <strong>{discovery.discovered_count}</strong> / {discovery.allowlist_count} skills autorisés. Exclusions actives :{" "}
              <span className="font-mono text-nexora-muted">
                {discovery.excluded_patterns.join(", ")}
              </span>
            </p>
          </section>
        ) : null}

        {/* Filtres */}
        <section className="nexora-panel flex flex-wrap items-center gap-3 rounded-2xl p-4">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-nexora-muted" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Rechercher un skill par slug, nom ou catégorie..."
              className="w-full rounded-xl border border-nexora-border bg-nexora-bg pl-9 pr-3 py-2 text-xs text-white focus:border-nexora-cyan focus:outline-none"
            />
          </div>
          <select
            aria-label="Filtrer par domaine"
            value={domainFilter}
            onChange={(e) => setDomainFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-nexora-bg px-3 py-2 text-xs text-white"
          >
            <option value="">Tous domaines</option>
            <option value="development">Development</option>
            <option value="audiovisual">Audiovisual</option>
            <option value="transverse">Transverse</option>
          </select>
          <select
            aria-label="Filtrer par statut"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-nexora-bg px-3 py-2 text-xs text-white"
          >
            <option value="">Tous statuts</option>
            <option value="QUARANTINED">QUARANTINED</option>
            <option value="PENDING_REVIEW">PENDING_REVIEW</option>
            <option value="APPROVED">APPROVED</option>
            <option value="REJECTED">REJECTED</option>
            <option value="DISABLED">DISABLED</option>
          </select>
          <select
            aria-label="Filtrer par risque"
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-nexora-bg px-3 py-2 text-xs text-white"
          >
            <option value="">Tous risques</option>
            <option value="low">low</option>
            <option value="medium">medium</option>
            <option value="high">high</option>
            <option value="critical">critical</option>
          </select>
          <button
            type="button"
            onClick={() => void loadSkills()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border px-3 py-2 font-mono text-xs text-nexora-muted hover:text-white"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Actualiser
          </button>
        </section>

        <div className="grid gap-6 lg:grid-cols-[1.25fr_1fr]">
          {/* Liste */}
          <section className="nexora-panel rounded-2xl p-4 space-y-3">
            <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
              Skills importés ({listData?.items.length ?? 0})
            </h2>
            {loading ? (
              <p className="py-8 text-center text-sm text-nexora-muted">Chargement...</p>
            ) : !listData || listData.items.length === 0 ? (
              <p className="py-8 text-center text-sm text-nexora-muted">
                Aucun skill importé correspondant aux filtres. Lancez « Importer en quarantaine ».
              </p>
            ) : (
              <div className="max-h-[600px] space-y-2 overflow-y-auto pr-1">
                {listData.items.map((item: SkillSummary) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedSkillId(item.id)}
                    className={`w-full rounded-xl border p-3.5 text-left transition ${
                      selectedSkillId === item.id
                        ? "border-nexora-cyan bg-nexora-panelSoft"
                        : "border-nexora-border bg-nexora-bg/60 hover:border-nexora-violet/50"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-white">
                        {item.slug}
                      </span>
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                            RISK_BADGE[item.risk_level] ?? RISK_BADGE.medium
                          }`}
                        >
                          {item.risk_level}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                            STATUS_BADGE[item.status] ?? STATUS_BADGE.DISCOVERED
                          }`}
                        >
                          {item.status}
                        </span>
                      </div>
                    </div>
                    <p className="mt-1 line-clamp-2 text-xs text-nexora-muted">
                      {item.description}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-3 font-mono text-[10px] text-nexora-muted">
                      <span>Domaine : {item.domain}</span>
                      <span>Catégorie : {item.category}</span>
                      <span>Score : {item.score_total}/100</span>
                      {item.has_scripts ? (
                        <span className="text-nexora-amber">Scripts: {item.script_files.length}</span>
                      ) : null}
                      {item.source_modified_detected ? (
                        <span className="text-nexora-pink">SHA-256 modifié</span>
                      ) : null}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>

          {/* Détail & Gouvernance CEO */}
          <aside className="nexora-panel rounded-2xl p-5 space-y-4">
            {!detail ? (
              <p className="py-12 text-center text-sm text-nexora-muted">
                Sélectionnez un skill pour inspecter son analyse statique, son score explicable et son historique de validation.
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-nexora-border pb-3">
                  <div>
                    <h3 className="font-mono text-sm font-semibold text-white">
                      {detail.skill.slug}
                    </h3>
                    <p className="text-xs text-nexora-muted">
                      {detail.skill.domain} · {detail.skill.category}
                    </p>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-1 font-mono text-[11px] ${
                      STATUS_BADGE[detail.skill.status] ?? ""
                    }`}
                  >
                    {detail.skill.status}
                  </span>
                </div>

                <div className="space-y-1 text-xs">
                  <p className="text-nexora-text">{detail.skill.description}</p>
                  <p className="font-mono text-[11px] text-nexora-muted break-all">
                    SHA-256 : {detail.skill.sha256_digest}
                  </p>
                  {detail.skill.unknown_metadata_fields.length > 0 ? (
                    <p className="font-mono text-[11px] text-nexora-amber">
                      Champs absents de la source (non fabriqués) :{" "}
                      {detail.skill.unknown_metadata_fields.join(", ")}
                    </p>
                  ) : null}
                </div>

                {/* Score explicable */}
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-mono uppercase text-nexora-cyan">Score explicable</span>
                    <span className="font-mono font-semibold text-white">
                      {detail.skill.score_total} / 100
                    </span>
                  </div>
                  <p className="text-nexora-text">
                    {String(detail.skill.score_breakdown.rationale ?? "Non calculé.")}
                  </p>
                  <p className="text-[11px] text-nexora-amber">
                    {String(
                      detail.skill.score_breakdown.safety_disclaimer ??
                        "Approbation humaine CEO requise.",
                    )}
                  </p>
                </div>

                {/* Analyse statique */}
                <div className="rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs space-y-2">
                  <p className="flex items-center gap-1.5 font-mono uppercase text-nexora-muted">
                    <ShieldAlert className="h-3.5 w-3.5 text-nexora-pink" />
                    Analyse statique (zéro exécution)
                  </p>
                  <p className="text-nexora-text">
                    {String(detail.static_analysis.summary ?? "En attente d'analyse.")}
                  </p>
                  {Array.isArray(detail.static_analysis.findings) &&
                  detail.static_analysis.findings.length > 0 ? (
                    <ul className="space-y-1 text-[11px]">
                      {(detail.static_analysis.findings as Array<Record<string, string>>).map(
                        (f, idx) => (
                          <li key={idx} className="text-nexora-amber">
                            [{f.severity}] {f.message}
                          </li>
                        ),
                      )}
                    </ul>
                  ) : (
                    <p className="text-[11px] text-nexora-emerald">
                      Aucun signal critique détecté dans les instructions.
                    </p>
                  )}
                </div>

                {/* Décision CEO */}
                <div className="space-y-2 border-t border-nexora-border pt-3">
                  <label className="block font-mono text-[11px] uppercase text-nexora-muted">
                    Motif de décision CEO / Gouvernance
                  </label>
                  <input
                    type="text"
                    value={reasonInput}
                    onChange={(e) => setReasonInput(e.target.value)}
                    className="w-full rounded-xl border border-nexora-border bg-nexora-bg px-3 py-2 text-xs text-white"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleAnalyze(detail.skill.id)}
                      className="inline-flex items-center gap-1 rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:border-nexora-cyan"
                    >
                      <AlertTriangle className="h-3.5 w-3.5" />
                      Réanalyser
                    </button>
                    {(detail.skill.status === "PENDING_REVIEW" ||
                      detail.skill.status === "DISABLED") && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          setPendingAction({
                            skillId: detail.skill.id,
                            action: "approve",
                            label: "Approuver (CEO)",
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-xl border border-nexora-emerald/60 bg-nexora-emerald/15 px-3 py-1.5 font-mono text-xs text-nexora-emerald"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Approuver (CEO)
                      </button>
                    )}
                    {detail.skill.status !== "REJECTED" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          setPendingAction({
                            skillId: detail.skill.id,
                            action: "reject",
                            label: "Rejeter",
                            destructive: true,
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-xl border border-nexora-pink/60 bg-nexora-pink/15 px-3 py-1.5 font-mono text-xs text-nexora-pink"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Rejeter
                      </button>
                    )}
                    {detail.skill.status === "APPROVED" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          setPendingAction({
                            skillId: detail.skill.id,
                            action: "disable",
                            label: "Désactiver",
                            destructive: true,
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-xl border border-nexora-amber/60 px-3 py-1.5 font-mono text-xs text-nexora-amber"
                      >
                        Désactiver
                      </button>
                    )}
                    {detail.skill.status === "DISABLED" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          setPendingAction({
                            skillId: detail.skill.id,
                            action: "reactivate",
                            label: "Soumettre à réactivation",
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-xl border border-nexora-cyan/60 px-3 py-1.5 font-mono text-xs text-nexora-cyan"
                      >
                        Réactiver (revue)
                      </button>
                    )}
                  </div>
                </div>

                {/* Historique des décisions */}
                <div className="space-y-2 border-t border-nexora-border pt-3">
                  <p className="font-mono text-[11px] uppercase text-nexora-muted">
                    Historique des révisions ({detail.review_history.length})
                  </p>
                  <div className="max-h-40 space-y-1.5 overflow-y-auto text-[11px]">
                    {detail.review_history.map((h) => (
                      <div
                        key={h.id}
                        className="rounded-lg border border-nexora-border/60 bg-nexora-bg/50 px-2.5 py-1.5"
                      >
                        <div className="flex justify-between font-mono text-[10px] text-nexora-muted">
                          <span>
                            {h.from_status} → {h.to_status}
                          </span>
                          <span>{new Date(h.created_at).toLocaleTimeString("fr-FR")}</span>
                        </div>
                        <p className="text-nexora-text">{h.reason}</p>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}
          </aside>
        </div>
      </div>

      <ConfirmDialog
        open={confirmImportOpen}
        title="Importer les skills autorisés en quarantaine"
        description="Seuls les 77 skills _agy de la liste blanche seront copiés en lecture seule dans la quarantaine. Aucun script ne sera exécuté et aucun skill ne sera approuvé automatiquement."
        confirmLabel="Lancer l'import sécurisé"
        busy={busy}
        onConfirm={() => void handleImportAll()}
        onCancel={() => setConfirmImportOpen(false)}
      />

      <ConfirmDialog
        open={pendingAction !== null}
        title={pendingAction ? `Confirmer : ${pendingAction.label}` : "Confirmer"}
        description={`Action gouvernée sur le skill avec motif : "${reasonInput}". Toute transition est tracée dans skill_review_history et audit_logs.`}
        confirmLabel={pendingAction?.label ?? "Confirmer"}
        destructive={pendingAction?.destructive}
        busy={busy}
        onConfirm={() => void executeSkillAction()}
        onCancel={() => setPendingAction(null)}
      />
    </AppShell>
  );
}
