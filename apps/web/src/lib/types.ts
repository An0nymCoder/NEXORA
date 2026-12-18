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
  | "system.health_changed"
  | "conversation.message_created"
  | "mission.created"
  | "mission.updated"
  | "mission.status_changed"
  | "mission.delegated"
  | "mission.report_generated";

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

export type MissionStatus =
  | "draft"
  | "planned"
  | "awaiting_approval"
  | "queued"
  | "running"
  | "blocked"
  | "review"
  | "completed"
  | "failed"
  | "cancelled";

export type MissionPriority = "low" | "normal" | "high" | "urgent";

export interface PlannedMissionDraft {
  ref_index: number;
  title: string;
  description: string;
  objective: string;
  department_slug: string;
  assigned_agent_slug: string;
  priority: MissionPriority;
  expected_result: string;
  expected_deliverables: string[];
  acceptance_criteria: string[];
  requires_ceo_approval: boolean;
  approval_reason: string | null;
  depends_on_indices: number[];
  subtasks: PlannedMissionDraft[];
}

export interface AwaAnalysisPayload {
  planner_mode?: "controlled_simulation" | "ai_gateway";
  ai_gateway_connected?: boolean;
  detected_intent?: string;
  targeted_departments?: string[];
  missing_information?: string[];
  sensitive_actions_detected?: string[];
  proposed_missions?: PlannedMissionDraft[];
  dispatched?: boolean;
}

export interface ConversationSummary {
  id: string;
  title: string;
  status: string;
  context_summary: string;
  message_count: number;
  mission_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessageItem {
  id: string;
  conversation_id: string;
  sender_type: string;
  sender_user_id: string | null;
  sender_agent_id: string | null;
  content: string;
  structured_payload: AwaAnalysisPayload;
  correlation_id: string | null;
  created_at: string;
}

export interface MissionLogItem {
  id: string;
  mission_id: string;
  entry_type: string;
  from_status: string | null;
  to_status: string | null;
  actor_user_id: string | null;
  actor_agent_id: string | null;
  message: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface DeliverableRef {
  label: string;
  location: string;
  kind: string;
}

export interface MissionSummary {
  id: string;
  conversation_id: string | null;
  parent_mission_id: string | null;
  department_id: string;
  department_slug: string;
  department_name: string;
  department_color: string;
  assigned_agent_id: string;
  assigned_agent_slug: string;
  assigned_agent_name: string;
  delegated_by_agent_slug: string | null;
  title: string;
  description: string;
  objective: string;
  original_ceo_request: string;
  priority: MissionPriority;
  status: MissionStatus;
  expected_result: string;
  expected_deliverables: string[];
  acceptance_criteria: string[];
  execution_summary: string;
  execution_error: string | null;
  deliverable_refs: DeliverableRef[];
  requires_ceo_approval: boolean;
  approval_notes: string;
  due_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  subtasks_count: number;
  depends_on_ids: string[];
}

export interface MissionListResponse {
  items: MissionSummary[];
  total: number;
  counts_by_status: Record<string, number>;
}

export interface MissionDetailResponse {
  mission: MissionSummary;
  subtasks: MissionSummary[];
  dependencies: MissionSummary[];
  blocks: MissionSummary[];
  logs: MissionLogItem[];
}

export interface ConversationDetailResponse {
  conversation: ConversationSummary;
  messages: ConversationMessageItem[];
  missions: MissionSummary[];
}

export interface ConversationReportResponse {
  conversation_id: string;
  generated_at: string;
  total_missions: number;
  counts_by_status: Record<string, number>;
  awaiting_ceo_approval: Array<{ id: string; title: string; requires_ceo_approval: boolean }>;
  completed_summaries: Array<{
    id: string;
    title: string;
    execution_summary: string;
    deliverable_refs: DeliverableRef[];
  }>;
  blocked_or_failed: Array<{
    id: string;
    title: string;
    status: string;
    execution_error: string | null;
  }>;
  factual_summary: string;
}
