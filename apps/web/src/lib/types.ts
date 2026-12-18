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
  active_agents_count: number;
  planned_agents_count: number;
}

export interface AgentSummary {
  id: string;
  slug: string;
  display_name: string;
  role_title: string;
  department_slug: string;
  department_name: string;
  department_color: string;
  mission: string;
  responsibilities: string[];
  phase: number;
  is_lead: boolean;
  is_enabled: boolean;
  is_executable: boolean;
  status: string;
  reports_to_slug: string | null;
}

export interface OrganizationSummary {
  id: string;
  slug: string;
  name: string;
  vision: string;
  status: string;
  created_at: string;
}

export interface OrganizationOverviewResponse {
  organization: OrganizationSummary | null;
  departments: DepartmentSummary[];
  phase_1_leads: AgentSummary[];
  phase_2_specialists_count: number;
  phase_2_enabled_count: number;
  active_missions_count: number | null;
  pending_approvals_count: number | null;
}
