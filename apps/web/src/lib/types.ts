export interface DependencyHealth {
  status: "up" | "down";
  latency_ms: number | null;
  detail: string | null;
}

export interface HealthResponse {
  status: "healthy" | "degraded";
  service: string;
  environment: string;
  dependencies: Record<string, DependencyHealth>;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface AuthSessionResponse {
  user: UserProfile;
  token_expires_at: string;
  token_jti: string;
}

export interface DepartmentSummary {
  id: string;
  slug: string;
  name: string;
  mission: string;
  color_hex: string;
  is_operational: boolean;
  lead_slug: string | null;
  lead_name: string | null;
  active_agents_count: number;
  planned_agents_count: number;
}

export interface AgentSummary {
  id: string;
  slug: string;
  display_name: string;
  role_title: string;
  department_id: string;
  department_slug: string;
  department_name: string;
  department_color: string;
  department_is_operational: boolean;
  mission: string;
  responsibilities: string[];
  exclusions: string[];
  governance_rules: Record<string, unknown>;
  ai_routing: Record<string, unknown>;
  phase: number;
  is_lead: boolean;
  is_enabled: boolean;
  is_executable: boolean;
  status: string;
  reports_to_slug: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface OrganizationSummary {
  id: string;
  slug: string;
  name: string;
  vision: string;
  status: string;
  created_at: string;
  updated_at: string | null;
}

export interface OrganizationOverviewResponse {
  organization: OrganizationSummary | null;
  departments: DepartmentSummary[];
  phase_1_leads: AgentSummary[];
  phase_2_specialists: AgentSummary[];
  phase_2_specialists_count: number;
  phase_2_enabled_count: number;
  active_missions_count: number | null;
  pending_approvals_count: number | null;
}

export interface DepartmentDetailResponse {
  department: DepartmentSummary;
  lead: AgentSummary | null;
  agents: AgentSummary[];
}

export interface AuditLogItem {
  id: string;
  actor_user_id: string | null;
  actor_type: string;
  action: string;
  target_type: string;
  target_id: string | null;
  status: string;
  correlation_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AuditLogListResponse {
  items: AuditLogItem[];
  total: number;
  page: number;
  page_size: number;
}

export type NexoraEventType =
  | "organization.updated"
  | "department.updated"
  | "agent.updated"
  | "agent.status_changed"
  | "audit.created"
  | "system.health_changed";

export interface EventEnvelope {
  id: string;
  sequence_id: number;
  type: NexoraEventType;
  aggregate_type: string;
  aggregate_id: string;
  actor_id: string | null;
  correlation_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export type SseConnectionState = "connected" | "reconnecting" | "disconnected";
