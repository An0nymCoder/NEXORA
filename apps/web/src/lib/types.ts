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
  | "mission.report_generated"
  | "runtime.session_started"
  | "runtime.progress"
  | "runtime.tool_requested"
  | "runtime.permission_required"
  | "runtime.error"
  | "runtime.session_completed"
  | "runtime.session_interrupted"
  | "skill.discovered"
  | "skill.imported"
  | "skill.analyzed"
  | "skill.status_changed"
  | "skill.distributed"
  | "awa.plan_created"
  | "awa.draft_approved"
  | "awa.draft_rejected"
  | "awa.conversation_turn";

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

export interface SelectedApprovedSkillRef {
  skill_id: string;
  slug: string;
  name: string;
  domain: string;
  category: string;
  score_total: number;
  sha256_digest: string;
  selection_reason: string;
}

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
  /** Sous-tâches uniquement : dépendances vers des missions principales externes. */
  depends_on_mission_indices?: number[];
  subtasks: PlannedMissionDraft[];
  complexity?: "low" | "medium" | "high" | "critical";
  estimated_effort?: string;
  required_competencies?: string[];
  selected_skills?: SelectedApprovedSkillRef[];
  constraints?: string[];
}

export interface AwaAnalysisPayload {
  planner_mode?:
    | "controlled_simulation"
    | "ai_gateway"
    | "structured_planner"
    | "antigravity_runtime"
    | "antigravity_llm";
  ai_gateway_connected?: boolean;
  provider_name?: string | null;
  model_name?: string | null;
  turn_type?: string;
  request_assessment?: "valid" | "ambiguous" | "incomplete";
  confidence_score?: number;
  detected_intent?: string;
  summary_reply?: string;
  reasoning_explanation?: string;
  uncertainties?: string[];
  targeted_departments?: string[];
  objectives?: string[];
  constraints?: string[];
  deliverables?: string[];
  missing_information?: string[];
  clarification_questions?: string[];
  sensitive_actions_detected?: string[];
  required_competencies?: string[];
  selected_approved_skills?: SelectedApprovedSkillRef[];
  skill_gaps?: string[];
  overall_complexity?: "low" | "medium" | "high" | "critical";
  runtime_used?: string | null;
  tool_permission_policy?: "strict";
  auto_execution_enabled?: boolean;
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

export type SkillStatus =
  | "DISCOVERED"
  | "QUARANTINED"
  | "PENDING_REVIEW"
  | "APPROVED"
  | "REJECTED"
  | "DISABLED";

export type SkillRiskLevel = "low" | "medium" | "high" | "critical";

export interface SkillDiscoveredItem {
  slug: string;
  name: string;
  description: string;
  domain: string;
  category: string;
  source_group: string;
  source_relative_path: string;
  canonical_source_path: string;
  sha256_digest: string;
  has_scripts: boolean;
  script_files: string[];
  already_imported: boolean;
  current_status: SkillStatus | null;
  source_modified_detected: boolean;
}

export interface SkillDiscoveryResponse {
  external_root: string;
  allowlist_count: number;
  discovered_count: number;
  excluded_patterns: string[];
  items: SkillDiscoveredItem[];
}

export interface SkillImportLogItem {
  id: string;
  skill_id: string | null;
  skill_slug: string;
  action: string;
  status_after: string | null;
  sha256_digest: string | null;
  source_path: string;
  actor_user_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SkillImportResponse {
  imported_count: number;
  updated_count: number;
  rejected_count: number;
  logs: SkillImportLogItem[];
}

export interface SkillReviewHistoryItem {
  id: string;
  skill_id: string;
  from_status: string;
  to_status: string;
  actor_user_id: string | null;
  reason: string;
  sha256_at_review: string | null;
  risk_level_at_review: string;
  created_at: string;
}

export interface SkillSummary {
  id: string;
  slug: string;
  name: string;
  description: string;
  domain: string;
  category: string;
  tags: string[];
  source_group: string;
  source_relative_path: string;
  status: SkillStatus;
  risk_level: SkillRiskLevel;
  sha256_digest: string;
  source_modified_detected: boolean;
  has_scripts: boolean;
  script_files: string[];
  unknown_metadata_fields: string[];
  score_total: number;
  score_breakdown: Record<string, unknown>;
  compatible_departments: string[];
  review_reason: string;
  reviewed_at: string | null;
  imported_at: string | null;
  last_analyzed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SkillListResponse {
  items: SkillSummary[];
  total: number;
  counts_by_status: Record<string, number>;
  counts_by_risk: Record<string, number>;
}

export interface SkillDetailResponse {
  skill: SkillSummary;
  declared_metadata: Record<string, unknown>;
  file_inventory: Array<Record<string, unknown>>;
  static_analysis: Record<string, unknown>;
  instructions_excerpt: string;
  review_history: SkillReviewHistoryItem[];
  import_logs: SkillImportLogItem[];
}

export interface MissionSkillSelectionItem {
  id: string;
  mission_id: string;
  skill_id: string;
  skill_slug: string;
  skill_name: string;
  skill_status: string;
  risk_level: string;
  sha256_verified: string;
  workspace_projection_path: string;
  selection_rationale: string;
  score_snapshot: number;
  is_active: boolean;
  created_at: string;
}

export interface AwaPlanDraftDetail {
  id: string;
  organization_id: string;
  conversation_id: string | null;
  source_message_id: string | null;
  created_by_user_id: string;
  reviewed_by_user_id: string | null;
  title: string;
  ceo_request: string;
  conversation_context: string;
  status: "NEEDS_CLARIFICATION" | "PENDING_CEO_APPROVAL" | "APPROVED" | "REJECTED";
  request_assessment: "valid" | "ambiguous" | "incomplete";
  planner_mode: string;
  provider_name?: string | null;
  model_name?: string | null;
  turn_type?: string;
  usage_stats?: Record<string, unknown>;
  ai_gateway_connected: boolean;
  runtime_used: string | null;
  tool_permission_policy: "strict";
  auto_execution_enabled: boolean;
  confidence_score: number;
  overall_complexity: "low" | "medium" | "high" | "critical";
  targeted_departments: string[];
  objectives: string[];
  constraints: string[];
  deliverables: string[];
  missing_information: string[];
  clarification_questions: string[];
  sensitive_actions_detected: string[];
  required_competencies: string[];
  selected_approved_skills: SelectedApprovedSkillRef[];
  skill_gaps: string[];
  created_mission_ids: string[];
  review_reason: string;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  analysis: AwaAnalysisPayload;
}

export interface AwaDraftListResponse {
  items: AwaPlanDraftDetail[];
  total: number;
  counts_by_status: Record<string, number>;
}

export interface AwaDraftApproveResponse {
  draft: AwaPlanDraftDetail;
  created_missions: MissionSummary[];
  projected_skills_count: number;
  auto_execution_triggered: boolean;
}

export interface AwaLlmStatusResponse {
  provider: string;
  model: string;
  effort: string;
  default_provider?: string;
  default_model?: string;
  planning_llm_enabled: boolean;
  mission_runtime_enabled: boolean;
  retry_attempts: number;
  timeout_seconds: number;
  max_conversation_turns: number;
  monthly_budget_usd?: number;
  monthly_token_limit?: number;
  budget_protection?: "disabled" | "usd" | "tokens" | "usd+tokens" | string;
  client_override_allowed?: boolean;
  monthly_usage?: {
    period_month?: string;
    calls_count?: number;
    input_tokens?: number;
    output_tokens?: number;
    total_tokens?: number;
    reserved_tokens?: number;
    reserved_usd?: number;
    /** null = coût indisponible (jamais assimilé à 0). */
    estimated_cost_usd?: number | null;
    cost_status?: "no_usage" | "local_free" | "known" | "estimated" | "partial" | "unavailable";
    unknown_cost_calls?: number;
  };
  available_providers: string[];
}

export interface RuntimeStatusResponse {
  configured_binary_path: string;
  binary_present: boolean;
  runtime_enabled: boolean;
  required_tool_permission: "strict";
  max_concurrent_sessions: number;
  default_timeout_seconds: number;
  workspaces_root: string;
}

export interface AwaConversationSummary {
  id: string;
  title: string;
  status: string;
  context_summary: string;
  analysis_state: string;
  identified_objectives: string[];
  identified_constraints: string[];
  missing_information: string[];
  planning_context: Record<string, unknown>;
  message_count: number;
  drafts_count: number;
  created_at: string;
  updated_at: string;
}

export interface AwaConversationDetailResponse {
  conversation: AwaConversationSummary;
  messages: ConversationMessageItem[];
  drafts: AwaPlanDraftDetail[];
}
