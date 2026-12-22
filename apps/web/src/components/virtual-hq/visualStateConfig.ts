import type { VirtualAgentVisualState } from "@/lib/types";

export const VISUAL_STATE_META: Record<
  VirtualAgentVisualState,
  {
    label: string;
    hex: string;
    badgeClass: string;
    dotClass: string;
  }
> = {
  AVAILABLE: {
    label: "Disponible",
    hex: "#10b981",
    badgeClass: "border-nexora-emerald/40 bg-nexora-emerald/15 text-nexora-emerald",
    dotClass: "bg-nexora-emerald",
  },
  PLANNING: {
    label: "Planification",
    hex: "#22d3ee",
    badgeClass: "border-nexora-cyan/40 bg-nexora-cyan/15 text-nexora-cyan",
    dotClass: "bg-nexora-cyan animate-pulse",
  },
  WORKING: {
    label: "En mission",
    hex: "#38bdf8",
    badgeClass: "border-sky-400/40 bg-sky-400/15 text-sky-300",
    dotClass: "bg-sky-400 animate-pulse",
  },
  COLLABORATING: {
    label: "En collaboration",
    hex: "#8b7cf6",
    badgeClass: "border-nexora-violet/40 bg-nexora-violet/15 text-nexora-violet",
    dotClass: "bg-nexora-violet animate-pulse",
  },
  WAITING: {
    label: "En attente",
    hex: "#f59e0b",
    badgeClass: "border-nexora-amber/40 bg-nexora-amber/15 text-nexora-amber",
    dotClass: "bg-nexora-amber",
  },
  PAUSED: {
    label: "En pause",
    hex: "#fbbf24",
    badgeClass: "border-amber-400/40 bg-amber-400/15 text-amber-300",
    dotClass: "bg-amber-400",
  },
  COMPLETED: {
    label: "Terminé",
    hex: "#34d399",
    badgeClass: "border-emerald-400/40 bg-emerald-400/15 text-emerald-300",
    dotClass: "bg-emerald-400",
  },
  FAILED: {
    label: "Échec",
    hex: "#f43f5e",
    badgeClass: "border-nexora-pink/50 bg-nexora-pink/15 text-nexora-pink",
    dotClass: "bg-nexora-pink",
  },
  OFFLINE: {
    label: "Hors ligne",
    hex: "#64748b",
    badgeClass: "border-slate-500/40 bg-slate-500/15 text-slate-300",
    dotClass: "bg-slate-500",
  },
  DISABLED: {
    label: "Désactivé",
    hex: "#475569",
    badgeClass: "border-slate-600/40 bg-slate-800/60 text-slate-400",
    dotClass: "bg-slate-600",
  },
};

export const VISUAL_STATE_ORDER: VirtualAgentVisualState[] = [
  "AVAILABLE",
  "PLANNING",
  "WORKING",
  "COLLABORATING",
  "WAITING",
  "PAUSED",
  "COMPLETED",
  "FAILED",
  "OFFLINE",
  "DISABLED",
];

export const HQ_MISSION_STATUS_LABELS: Record<string, string> = {
  draft: "Brouillon",
  planned: "Planifiée",
  awaiting_approval: "En attente CEO",
  queued: "En file",
  running: "En cours",
  blocked: "Bloquée",
  review: "En revue",
  completed: "Terminée",
  failed: "Échouée",
  cancelled: "Annulée",
};

export const HQ_READINESS_LABELS: Record<string, string> = {
  not_ready: "Non prête",
  draft: "Brouillon",
  pending_approval: "En attente CEO",
  approved: "Approuvée",
  prepared: "Préparée",
  ready: "Prête",
  locked: "Verrouillée",
  running: "En exécution",
  completed: "Terminée",
  cancelled: "Annulée",
};

export const HQ_COLLAB_STATUS_LABELS: Record<string, string> = {
  PENDING: "En attente",
  ACCEPTED: "Acceptée",
  REJECTED: "Refusée",
  CANCELLED: "Annulée",
  EXPIRED: "Expirée",
  CLOSED: "Clôturée",
};

export const HQ_VALIDATION_LABELS: Record<string, string> = {
  pending: "En attente",
  validated: "Validé",
  rejected: "Refusé",
  PENDING: "En attente",
  VALIDATED: "Validé",
  REJECTED: "Refusé",
};

export const HQ_EVENT_LABELS: Record<string, string> = {
  "organization.updated": "Organisation mise à jour",
  "department.updated": "Département mis à jour",
  "agent.updated": "Agent mis à jour",
  "agent.status_changed": "Statut agent modifié",
  "mission.created": "Mission créée",
  "mission.updated": "Mission mise à jour",
  "mission.status_changed": "Statut mission modifié",
  "mission.delegated": "Mission déléguée",
  "mission.cancelled": "Mission annulée",
  "mission.report_generated": "Rapport généré",
  "collaboration.requested": "Collaboration demandée",
  "collaboration.accepted": "Collaboration acceptée",
  "collaboration.rejected": "Collaboration refusée",
  "collaboration.closed": "Collaboration clôturée",
  "governance.approval_required": "Validation CEO requise",
  "governance.approved": "Décision approuvée",
  "governance.rejected": "Décision refusée",
  "workflow.created": "Workflow créé",
  "workflow.transitioned": "Étape actualisée",
  "workflow.blocked": "Workflow bloqué",
  "awa.plan_created": "Plan Awa créé",
  "awa.draft_approved": "Plan Awa approuvé",
  "awa.draft_rejected": "Plan Awa refusé",
  "agent.message.created": "Message inter-équipes",
};

export const HQ_MESSAGE_TYPE_LABELS: Record<string, string> = {
  INFORMATION_REQUEST: "Demande d'information",
  INFORMATION_RESPONSE: "Réponse",
  COLLABORATION_REQUEST: "Demande de collaboration",
  COLLABORATION_RESPONSE: "Réponse collaboration",
  TASK_NOTIFICATION: "Notification de tâche",
  DEPENDENCY_NOTIFICATION: "Dépendance",
  DELIVERABLE_HANDOFF: "Transmission livrable",
  BLOCKER_REPORT: "Signalement blocage",
  PROGRESS_REPORT: "Point d'avancement",
  APPROVAL_REQUEST: "Demande d'accord",
  APPROVAL_RESPONSE: "Décision d'accord",
  SYSTEM_NOTIFICATION: "Notification interne",
};
