"use client";

import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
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

const STATUS_LABEL: Record<string, string> = {
  DISCOVERED: "Découvert",
  QUARANTINED: "Quarantaine",
  PENDING_REVIEW: "En validation",
  APPROVED: "Approuvé",
  REJECTED: "Rejeté",
  DISABLED: "Désactivé",
};

const RISK_BADGE: Record<string, string> = {
  low: "border-nexora-emerald/40 bg-nexora-emerald/10 text-nexora-emerald",
  medium: "border-nexora-amber/40 bg-nexora-amber/10 text-nexora-amber",
  high: "border-nexora-pink/50 bg-nexora-pink/10 text-nexora-pink",
  critical: "border-red-500/60 bg-red-500/15 text-red-300",
};

const RISK_LABEL: Record<string, string> = {
  low: "Faible",
  medium: "Modéré",
  high: "Élevé",
  critical: "Critique",
};

const DOMAIN_OPTIONS = [
  { value: "", label: "Tous domaines" },
  { value: "development", label: "Développement" },
  { value: "audiovisual", label: "Audiovisuel" },
  { value: "social-media", label: "Réseaux sociaux" },
  { value: "opportunities", label: "Opportunités" },
  { value: "transverse", label: "Transverse" },
];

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
  const detailReqSeqRef = useRef(0);
  const sseDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [listData, setListData] = useState<SkillListResponse | null>(null);
  const [discovery, setDiscovery] = useState<SkillDiscoveryResponse | null>(null);
  const [selectedSkillId, setSelectedSkillId] = useState<string | null>(null);
  const [detail, setDetail] = useState<SkillDetailResponse | null>(null);

  const [statusFilter, setStatusFilter] = useState("");
  const [domainFilter, setDomainFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  // Audit integrity: never prefill CEO decision reason!
  const [reasonInput, setReasonInput] = useState("");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [confirmImportOpen, setConfirmImportOpen] = useState(false);
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const loadSkills = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      const params = new URLSearchParams();
      if (statusFilter) params.set("status", statusFilter);
      if (domainFilter) params.set("domain", domainFilter);
      if (riskFilter) params.set("risk_level", riskFilter);
      if (debouncedSearch.trim()) params.set("search", debouncedSearch.trim());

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
        setError(err instanceof ApiError ? err.message : "Erreur de chargement du catalogue.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [domainFilter, riskFilter, debouncedSearch, statusFilter],
  );

  const loadDetail = useCallback(async (skillId: string) => {
    const seq = ++detailReqSeqRef.current;
    try {
      const res = await apiRequest<SkillDetailResponse>(`/api/skills/${skillId}`);
      if (seq !== detailReqSeqRef.current) return;
      setDetail(res);
    } catch (err) {
      if (seq !== detailReqSeqRef.current) return;
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Impossible de charger le skill.");
    }
  }, []);

  useEffect(() => {
    void loadSkills(false);
    return () => {
      if (sseDebounceRef.current) clearTimeout(sseDebounceRef.current);
    };
  }, [loadSkills]);

  useEffect(() => {
    if (selectedSkillId) {
      void loadDetail(selectedSkillId);
    }
  }, [loadDetail, selectedSkillId]);

  const handleEvent = useCallback(
    (event: EventEnvelope) => {
      if (event.type.startsWith("skill.")) {
        if (sseDebounceRef.current) clearTimeout(sseDebounceRef.current);
        sseDebounceRef.current = setTimeout(() => {
          void loadSkills(true);
          if (selectedSkillId && event.aggregate_id === selectedSkillId) {
            void loadDetail(selectedSkillId);
          }
        }, 300);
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
        `${res.discovered_count} compétence(s) autorisée(s) découverte(s) (exclusions respectées : ${res.excluded_patterns.join(", ")}).`,
      );
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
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
        `Import terminé : ${res.imported_count} importée(s) en quarantaine/revue, ${res.updated_count} mise(s) à jour, ${res.rejected_count} rejetée(s).`,
      );
      await loadSkills(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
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
      await loadSkills(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Analyse statique impossible.");
    } finally {
      setBusy(false);
    }
  }

  function requestSkillAction(action: PendingAction) {
    setError(null);
    if (
      (action.action === "reject" || action.action === "disable") &&
      reasonInput.trim().length < 3
    ) {
      setError("Veuillez renseigner un motif clair (3 caractères min.) avant de rejeter ou désactiver.");
      return;
    }
    setPendingAction(action);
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
      setReasonInput("");
      setNotice(
        `Statut mis à jour : ${updated.skill.slug} → ${STATUS_LABEL[updated.skill.status] ?? updated.skill.status}.`,
      );
      await loadSkills(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        routerRef.current.push("/login");
        routerRef.current.refresh();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Transition refusée.");
    } finally {
      setPendingAction(null);
      setBusy(false);
    }
  }

  const counts = listData?.counts_by_status ?? {};
  const scoreBreakdown = detail?.skill.score_breakdown ?? {};
  const staticAnalysis = detail?.static_analysis ?? {};
  const declaredMetadataEntries = detail ? Object.entries(detail.declared_metadata ?? {}) : [];

  return (
    <AppShell userEmail={userEmail} sseStatus={sseStatus} onReconnectSse={reconnect}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
              Compétences &amp; Quarantaine
            </p>
            <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold text-white">
              <ShieldCheck className="h-5 w-5 text-nexora-emerald" />
              Catalogue gouverné des compétences
            </h1>
            <p className="mt-1 text-xs text-nexora-muted">
              Chaque compétence est analysée statiquement comme source non fiable. Aucun script n&apos;est exécuté et aucune approbation n&apos;est automatique.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleDiscover()}
              className="inline-flex items-center gap-2 rounded-xl border border-nexora-cyan/50 bg-nexora-panelSoft px-4 py-2 font-mono text-xs text-nexora-cyan transition hover:bg-nexora-cyan/10 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Découvrir le catalogue
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setConfirmImportOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl border border-nexora-violet bg-nexora-violet/20 px-4 py-2 font-mono text-xs text-white transition hover:bg-nexora-violet/35 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            >
              <Download className="h-3.5 w-3.5" />
              Importer en quarantaine
            </button>
          </div>
        </div>

        {/* KPIs */}
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {[
            { label: "Total importées", value: listData?.total ?? 0, tone: "text-white" },
            { label: "Quarantaine", value: counts.QUARANTINED ?? 0, tone: "text-nexora-amber" },
            { label: "En validation CEO", value: counts.PENDING_REVIEW ?? 0, tone: "text-nexora-cyan" },
            { label: "Approuvées (CEO)", value: counts.APPROVED ?? 0, tone: "text-nexora-emerald" },
            {
              label: "Rejetées / Désactivées",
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
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-4 py-3 text-sm text-nexora-pink"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}
        {notice ? (
          <div
            role="status"
            className="flex items-center gap-2 rounded-xl border border-nexora-emerald/40 bg-nexora-emerald/10 px-4 py-3 text-sm text-nexora-emerald"
          >
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{notice}</span>
          </div>
        ) : null}

        {discovery ? (
          <section className="nexora-panel rounded-2xl p-4 text-xs">
            <p className="font-mono uppercase tracking-wider text-nexora-cyan">
              Dernière découverte lecture seule
            </p>
            <p className="mt-1 text-nexora-text">
              Source : <span className="font-mono">{discovery.external_root}</span> —{" "}
              <strong>{discovery.discovered_count}</strong> / {discovery.allowlist_count}{" "}
              compétences autorisées. Exclusions actives :{" "}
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
              aria-label="Rechercher une compétence"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Rechercher par identifiant, nom ou catégorie..."
              className="w-full rounded-xl border border-nexora-border bg-nexora-bg py-2 pl-9 pr-3 text-xs text-white focus:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
            />
          </div>
          <select
            aria-label="Filtrer par domaine"
            value={domainFilter}
            onChange={(e) => setDomainFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-nexora-bg px-3 py-2 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            {DOMAIN_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Filtrer par statut"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-nexora-bg px-3 py-2 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <option value="">Tous statuts</option>
            <option value="QUARANTINED">Quarantaine</option>
            <option value="PENDING_REVIEW">En validation</option>
            <option value="APPROVED">Approuvé</option>
            <option value="REJECTED">Rejeté</option>
            <option value="DISABLED">Désactivé</option>
          </select>
          <select
            aria-label="Filtrer par risque"
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value)}
            className="rounded-xl border border-nexora-border bg-nexora-bg px-3 py-2 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <option value="">Tous risques</option>
            <option value="low">Faible</option>
            <option value="medium">Modéré</option>
            <option value="high">Élevé</option>
            <option value="critical">Critique</option>
          </select>
          <button
            type="button"
            onClick={() => void loadSkills(false)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-nexora-border px-3 py-2 font-mono text-xs text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Actualiser
          </button>
        </section>

        <div className="grid gap-6 lg:grid-cols-[1.25fr_1fr]">
          {/* Liste */}
          <section className="nexora-panel space-y-3 rounded-2xl p-4">
            <h2 className="font-mono text-xs uppercase tracking-wider text-nexora-muted">
              Compétences importées ({listData?.items.length ?? 0})
            </h2>
            {loading && !listData ? (
              <p className="py-8 text-center text-sm text-nexora-muted">Chargement...</p>
            ) : !listData || listData.items.length === 0 ? (
              <p className="py-8 text-center text-sm text-nexora-muted">
                Aucune compétence correspondant aux filtres. Lancez « Importer en quarantaine ».
              </p>
            ) : (
              <div className="max-h-[680px] space-y-2 overflow-y-auto pr-1">
                {listData.items.map((item: SkillSummary) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedSkillId(item.id)}
                    className={`w-full rounded-xl border p-3.5 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 ${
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
                          {RISK_LABEL[item.risk_level] ?? item.risk_level}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                            STATUS_BADGE[item.status] ?? STATUS_BADGE.DISCOVERED
                          }`}
                        >
                          {STATUS_LABEL[item.status] ?? item.status}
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
                        <span className="text-nexora-amber">
                          Scripts : {item.script_files.length}
                        </span>
                      ) : null}
                      {item.source_modified_detected ? (
                        <span className="text-nexora-pink">Empreinte modifiée</span>
                      ) : null}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>

          {/* Détail & Gouvernance CEO */}
          <aside className="nexora-panel space-y-4 rounded-2xl p-5">
            {!detail ? (
              <p className="py-12 text-center text-sm text-nexora-muted">
                Sélectionnez une compétence pour inspecter son analyse statique, son score explicable et son historique de validation.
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
                    {STATUS_LABEL[detail.skill.status] ?? detail.skill.status}
                  </span>
                </div>

                <div className="space-y-1 text-xs">
                  <p className="text-nexora-text">{detail.skill.description}</p>
                  <p className="break-all font-mono text-[11px] text-nexora-muted">
                    Empreinte : {detail.skill.sha256_digest}
                  </p>
                  {detail.skill.unknown_metadata_fields.length > 0 ? (
                    <p className="font-mono text-[11px] text-nexora-amber">
                      Champs absents de la source :{" "}
                      {detail.skill.unknown_metadata_fields.join(", ")}
                    </p>
                  ) : null}
                </div>

                {/* Score explicable */}
                <div className="space-y-1.5 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono uppercase text-nexora-cyan">Score explicable</span>
                    <span className="font-mono font-semibold text-white">
                      {detail.skill.score_total} / 100
                    </span>
                  </div>
                  <p className="text-nexora-text">
                    {typeof scoreBreakdown.rationale === "string" && scoreBreakdown.rationale
                      ? scoreBreakdown.rationale
                      : "Non calculé."}
                  </p>
                  <p className="text-[11px] text-nexora-amber">
                    {typeof scoreBreakdown.safety_disclaimer === "string" &&
                    scoreBreakdown.safety_disclaimer
                      ? scoreBreakdown.safety_disclaimer
                      : "Approbation humaine CEO requise."}
                  </p>
                </div>

                {/* Analyse statique */}
                <div className="space-y-2 rounded-xl border border-nexora-border bg-nexora-bg/60 p-3 text-xs">
                  <p className="flex items-center gap-1.5 font-mono uppercase text-nexora-muted">
                    <ShieldAlert className="h-3.5 w-3.5 text-nexora-pink" />
                    Analyse statique (zéro exécution)
                  </p>
                  <p className="text-nexora-text">
                    {typeof staticAnalysis.summary === "string" && staticAnalysis.summary
                      ? staticAnalysis.summary
                      : "En attente d'analyse."}
                  </p>
                  {Array.isArray(staticAnalysis.findings) && staticAnalysis.findings.length > 0 ? (
                    <ul className="space-y-1 text-[11px]">
                      {(staticAnalysis.findings as Array<Record<string, string>>).map((f, idx) => (
                        <li key={idx} className="text-nexora-amber">
                          [{f.severity}] {f.message}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-[11px] text-nexora-emerald">
                      Aucun signal critique détecté dans les instructions.
                    </p>
                  )}
                </div>

                {/* Panneaux repliables : instructions, inventaire, métadonnées, logs d'import */}
                <div className="space-y-2">
                  {detail.instructions_excerpt ? (
                    <details className="group rounded-xl border border-nexora-border bg-nexora-bg/50 p-3 text-xs">
                      <summary className="flex cursor-pointer list-none items-center justify-between font-mono text-[11px] uppercase text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 rounded">
                        <span>Extrait des instructions</span>
                        <ChevronDown className="h-3.5 w-3.5 transition group-open:rotate-180" />
                      </summary>
                      <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-[#0a0f1a] p-2.5 font-mono text-[11px] text-nexora-text">
                        {detail.instructions_excerpt}
                      </pre>
                    </details>
                  ) : null}

                  {detail.file_inventory.length > 0 ? (
                    <details className="group rounded-xl border border-nexora-border bg-nexora-bg/50 p-3 text-xs">
                      <summary className="flex cursor-pointer list-none items-center justify-between font-mono text-[11px] uppercase text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 rounded">
                        <span>Inventaire des fichiers ({detail.file_inventory.length})</span>
                        <ChevronDown className="h-3.5 w-3.5 transition group-open:rotate-180" />
                      </summary>
                      <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto font-mono text-[11px] text-nexora-text">
                        {detail.file_inventory.map((file, idx) => (
                          <li
                            key={idx}
                            className="flex items-center justify-between gap-2 rounded bg-[#0a0f1a] px-2 py-1"
                          >
                            <span className="truncate">
                              {String(file.path ?? file.name ?? file.relative_path ?? `fichier-${idx + 1}`)}
                            </span>
                            {file.size_bytes !== undefined ? (
                              <span className="shrink-0 text-[10px] text-nexora-muted">
                                {Number(file.size_bytes).toLocaleString("fr-FR")} o
                              </span>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    </details>
                  ) : null}

                  {declaredMetadataEntries.length > 0 ? (
                    <details className="group rounded-xl border border-nexora-border bg-nexora-bg/50 p-3 text-xs">
                      <summary className="flex cursor-pointer list-none items-center justify-between font-mono text-[11px] uppercase text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 rounded">
                        <span>Métadonnées déclarées ({declaredMetadataEntries.length})</span>
                        <ChevronDown className="h-3.5 w-3.5 transition group-open:rotate-180" />
                      </summary>
                      <dl className="mt-2 max-h-40 space-y-1 overflow-y-auto font-mono text-[11px]">
                        {declaredMetadataEntries.map(([key, val]) => (
                          <div
                            key={key}
                            className="flex flex-wrap justify-between gap-2 rounded bg-[#0a0f1a] px-2 py-1"
                          >
                            <dt className="text-nexora-muted">{key}</dt>
                            <dd className="break-all text-white">
                              {typeof val === "object" ? JSON.stringify(val) : String(val)}
                            </dd>
                          </div>
                        ))}
                      </dl>
                    </details>
                  ) : null}

                  {detail.import_logs.length > 0 ? (
                    <details className="group rounded-xl border border-nexora-border bg-nexora-bg/50 p-3 text-xs">
                      <summary className="flex cursor-pointer list-none items-center justify-between font-mono text-[11px] uppercase text-nexora-muted hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70 rounded">
                        <span>Journal d&apos;import ({detail.import_logs.length})</span>
                        <ChevronDown className="h-3.5 w-3.5 transition group-open:rotate-180" />
                      </summary>
                      <ul className="mt-2 max-h-40 space-y-1.5 overflow-y-auto text-[11px]">
                        {detail.import_logs.map((log) => (
                          <li
                            key={log.id}
                            className="rounded bg-[#0a0f1a] px-2 py-1.5 font-mono"
                          >
                            <div className="flex justify-between gap-2 text-[10px] text-nexora-muted">
                              <span className="text-nexora-cyan">{log.action}</span>
                              <span>{new Date(log.created_at).toLocaleString("fr-FR")}</span>
                            </div>
                            <p className="mt-0.5 truncate text-[10px] text-nexora-text">
                              {log.source_path}
                            </p>
                          </li>
                        ))}
                      </ul>
                    </details>
                  ) : null}
                </div>

                {/* Décision CEO */}
                <div className="space-y-2 border-t border-nexora-border pt-3">
                  <label
                    htmlFor="skill-decision-reason"
                    className="block font-mono text-[11px] uppercase text-nexora-muted"
                  >
                    Motif de décision CEO (obligatoire pour rejeter / désactiver)
                  </label>
                  <input
                    id="skill-decision-reason"
                    type="text"
                    aria-label="Motif de décision CEO"
                    value={reasonInput}
                    onChange={(e) => setReasonInput(e.target.value)}
                    placeholder="Précisez la justification de votre décision..."
                    className="w-full rounded-xl border border-nexora-border bg-nexora-bg px-3 py-2 text-xs text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleAnalyze(detail.skill.id)}
                      className="inline-flex items-center gap-1 rounded-xl border border-nexora-border px-3 py-1.5 font-mono text-xs text-nexora-cyan hover:border-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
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
                          requestSkillAction({
                            skillId: detail.skill.id,
                            action: "approve",
                            label: "Approuver (CEO)",
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-xl border border-nexora-emerald/60 bg-nexora-emerald/15 px-3 py-1.5 font-mono text-xs text-nexora-emerald focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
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
                          requestSkillAction({
                            skillId: detail.skill.id,
                            action: "reject",
                            label: "Rejeter",
                            destructive: true,
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-xl border border-nexora-pink/60 bg-nexora-pink/15 px-3 py-1.5 font-mono text-xs text-nexora-pink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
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
                          requestSkillAction({
                            skillId: detail.skill.id,
                            action: "disable",
                            label: "Désactiver",
                            destructive: true,
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-xl border border-nexora-amber/60 px-3 py-1.5 font-mono text-xs text-nexora-amber focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
                      >
                        Désactiver
                      </button>
                    )}
                    {detail.skill.status === "DISABLED" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          requestSkillAction({
                            skillId: detail.skill.id,
                            action: "reactivate",
                            label: "Soumettre à réactivation",
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-xl border border-nexora-cyan/60 px-3 py-1.5 font-mono text-xs text-nexora-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400/70"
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
                            {STATUS_LABEL[h.from_status] ?? h.from_status} →{" "}
                            {STATUS_LABEL[h.to_status] ?? h.to_status}
                          </span>
                          <span>{new Date(h.created_at).toLocaleString("fr-FR")}</span>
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
        title="Importer les compétences autorisées en quarantaine"
        description="Seules les compétences figurant dans la liste autorisée seront copiées en lecture seule dans la quarantaine. Aucun script ne sera exécuté et aucune approbation n'est automatique."
        confirmLabel="Lancer l'import sécurisé"
        busy={busy}
        onConfirm={() => void handleImportAll()}
        onCancel={() => setConfirmImportOpen(false)}
      />

      <ConfirmDialog
        open={pendingAction !== null}
        title={pendingAction ? `Confirmer : ${pendingAction.label}` : "Confirmer"}
        description={`Action gouvernée sur la compétence avec motif : "${reasonInput.trim() || "Décision CEO"}". Toute décision est journalisée et conservée dans l'historique de révision.`}
        confirmLabel={pendingAction?.label ?? "Confirmer"}
        destructive={pendingAction?.destructive}
        busy={busy}
        onConfirm={() => void executeSkillAction()}
        onCancel={() => setPendingAction(null)}
      />
    </AppShell>
  );
}
