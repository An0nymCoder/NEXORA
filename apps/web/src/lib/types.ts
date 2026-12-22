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
  | "awa.conversation_turn"
  | "orchestration.created"
  | "orchestration.updated"
  | "task.assigned"
  | "task.reassigned"
  | "task.ready"
  | "task.blocked"
  | "collaboration.requested"
  | "collaboration.accepted"
  | "collaboration.rejected"
  | "agent.message.created"
  | "message.sent"
  | "workflow.created"
  | "workflow.transitioned"
  | "workflow.blocked"
  | "governance.approval_required"
  | "governance.approved"
  | "governance.rejected"
  | "mission.cancelled";

export interface EventEnvelope {
  id: string;
  sequence_id: number;
  type: NexoraEventType;
  aggregate_type: string;
  aggregate_id: string;
  organization_id?: string | null;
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
  sandbox_mode?: "docker" | "host";
  docker_image?: string;
  sandbox_network_mode?: "none";
  docker_available?: boolean;
  sandbox_image_present?: boolean;
  seccomp_profile_present?: boolean;
  cgroup_v2_available?: boolean;
  lot_1_agents?: string[];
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

export type OrchestrationStatus =
  | "ACTIVE"
  | "READY"
  | "BLOCKED"
  | "COMPLETED"
  | "CANCELLED";

export type Phase5TaskStatus =
  | "PENDING_ASSIGNMENT"
  | "ASSIGNED"
  | "BLOCKED"
  | "READY"
  | "AWAITING_APPROVAL"
  | "CANCELLED"
  | "IN_PROGRESS"
  | "COMPLETED"
  | "FAILED";

export interface OrchestrationTaskItem {
  id: string;
  orchestration_id: string;
  mission_id: string;
  mission_title: string;
  mission_status: string;
  mission_priority: string;
  status: Phase5TaskStatus;
  previous_status: string | null;
  assigned_agent_id: string | null;
  assigned_agent_slug: string | null;
  assigned_agent_name: string | null;
  wave: number;
  is_parallel: boolean;
  dependency_ids: string[];
  external_dependency_ids: string[];
  blocked_reason: string;
  requires_ceo_approval: boolean;
  ready_at: string | null;
  prepared_at: string | null;
}

export interface OrchestrationSummary {
  id: string;
  organization_id: string;
  mission_id: string;
  mission_title: string;
  mission_status: string;
  status: OrchestrationStatus;
  strategy: "dependency_wave";
  idempotency_key: string | null;
  created_by_user_id: string | null;
  task_count: number;
  ready_count: number;
  blocked_count: number;
  pending_assignment_count: number;
  awaiting_approval_count: number;
  completed_count: number;
  cancelled_count: number;
  failed_count: number;
  workflow_instance_id: string | null;
  idempotent_replay: boolean;
  last_evaluated_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface OrchestrationDetail extends OrchestrationSummary {
  tasks: OrchestrationTaskItem[];
}

export interface OrchestrationListResponse {
  items: OrchestrationSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface TaskAssignmentItem {
  id: string;
  organization_id: string;
  mission_id: string;
  mission_title: string;
  orchestration_task_id: string | null;
  agent_id: string;
  agent_slug: string;
  agent_name: string;
  department_id: string;
  department_slug: string;
  status: "ACTIVE" | "REASSIGNED" | "CANCELLED";
  reason: string;
  assigned_by_user_id: string | null;
  assigned_by_agent_id: string | null;
  idempotency_key: string | null;
  created_at: string;
  ended_at: string | null;
}

export interface AssignmentListResponse {
  items: TaskAssignmentItem[];
  total: number;
  page: number;
  page_size: number;
}

export type MessageType =
  | "INFORMATION_REQUEST"
  | "INFORMATION_RESPONSE"
  | "COLLABORATION_REQUEST"
  | "COLLABORATION_RESPONSE"
  | "TASK_NOTIFICATION"
  | "DEPENDENCY_NOTIFICATION"
  | "DELIVERABLE_HANDOFF"
  | "BLOCKER_REPORT"
  | "PROGRESS_REPORT"
  | "APPROVAL_REQUEST"
  | "APPROVAL_RESPONSE"
  | "SYSTEM_NOTIFICATION";

export interface AgentMessageItem {
  id: string;
  organization_id: string;
  mission_id: string;
  subtask_id: string | null;
  sender_agent_id: string | null;
  sender_agent_slug: string | null;
  sender_user_id: string | null;
  recipient_agent_id: string | null;
  recipient_agent_slug: string | null;
  recipient_user_id: string | null;
  message_type: MessageType;
  content: string;
  structured_payload: Record<string, unknown>;
  status: string;
  thread_key: string;
  correlation_id: string | null;
  reply_to_message_id: string | null;
  read_at: string | null;
  idempotency_key: string | null;
  created_at: string;
}

export interface MessageListResponse {
  items: AgentMessageItem[];
  total: number;
  page: number;
  page_size: number;
  unread_count: number;
}

export interface MessageThreadSummary {
  thread_key: string;
  mission_id: string | null;
  message_count: number;
  last_message_at: string;
  unread_count: number;
  last_message: AgentMessageItem | null;
}

export interface ConversationListResponse {
  items: MessageThreadSummary[];
  total: number;
}

export interface MessageReadResponse {
  message: AgentMessageItem;
  marked_read: boolean;
}

export interface CollaborationRequestItem {
  id: string;
  organization_id: string;
  mission_id: string;
  mission_title: string;
  requester_agent_id: string;
  requester_agent_slug: string;
  requester_agent_name: string;
  target_agent_id: string;
  target_agent_slug: string;
  target_agent_name: string;
  request_message_id: string | null;
  response_message_id: string | null;
  status: "PENDING" | "ACCEPTED" | "REJECTED" | "CANCELLED" | "EXPIRED";
  approval_status: "NOT_REQUIRED" | "PENDING" | "APPROVED" | "REJECTED";
  requires_ceo_approval: boolean;
  scope: string;
  requested_by_user_id: string | null;
  decided_by_user_id: string | null;
  decision_reason: string;
  governance_request_id: string | null;
  responded_at: string | null;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CollaborationListResponse {
  items: CollaborationRequestItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface WorkflowStepItem {
  id: string;
  workflow_instance_id: string;
  mission_id: string;
  mission_title: string;
  orchestration_task_id: string | null;
  step_key: string;
  sequence: number;
  wave: number;
  is_parallel: boolean;
  status: Phase5TaskStatus;
  depends_on_step_ids: string[];
  assigned_agent_slug: string | null;
}

export interface WorkflowTransitionItem {
  id: string;
  workflow_instance_id: string;
  workflow_step_id: string | null;
  from_status: string;
  to_status: string;
  trigger: string;
  reason: string;
  actor_user_id: string | null;
  idempotency_key: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface WorkflowSummary {
  id: string;
  organization_id: string;
  definition_id: string;
  mission_id: string;
  mission_title: string;
  orchestration_id: string;
  name: string;
  strategy: string;
  version: number;
  status: OrchestrationStatus;
  current_wave: number;
  step_count: number;
  ready_steps: number;
  blocked_steps: number;
  created_at: string;
  updated_at: string;
}

export interface WorkflowDetail extends WorkflowSummary {
  steps: WorkflowStepItem[];
  transitions: WorkflowTransitionItem[];
}

export interface WorkflowListResponse {
  items: WorkflowSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface WorkflowStepTransitionResponse {
  workflow: WorkflowDetail;
  transition: WorkflowTransitionItem;
}

export interface GovernanceRequestItem {
  id: string;
  organization_id: string;
  mission_id: string | null;
  mission_title: string | null;
  collaboration_request_id: string | null;
  request_type: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
  requested_by_user_id: string | null;
  requested_by_agent_id: string | null;
  decided_by_user_id: string | null;
  payload: Record<string, unknown>;
  reason: string;
  decision_reason: string;
  idempotency_key: string | null;
  decided_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface GovernanceListResponse {
  items: GovernanceRequestItem[];
  total: number;
  page: number;
  page_size: number;
  counts_by_status: Record<string, number>;
}

export interface GovernanceDecisionResponse {
  request: GovernanceRequestItem;
  collaboration_status: string | null;
}

export interface MissionActionResponse {
  mission_id: string;
  previous_status: string;
  new_status: string;
  governance_request: GovernanceRequestItem | null;
}

export interface SupervisionOverview {
  organization_id: string;
  missions_total: number;
  missions_by_status: Record<string, number>;
  missions_preparing: number;
  missions_awaiting_validation: number;
  missions_blocked: number;
  missions_ready_for_execution: number;
  orchestrations_total: number;
  orchestrations_by_status: Record<string, number>;
  workflows_total: number;
  workflows_by_status: Record<string, number>;
  active_assignments: number;
  enabled_leads: number;
  disabled_specialists: number;
  pending_collaborations: number;
  pending_governance_requests: number;
  phase6_execution_locked?: boolean;
  missions_awaiting_execution_auth?: number;
  runtime_sessions_active?: number;
  outbox_pending_count?: number;
  outbox_failed_count?: number;
  budget_spent_usd?: number;
  budget_limit_usd?: number;
  recent_events: EventEnvelope[];
  counts_by_status_meta: Record<string, unknown>;
}

export interface AgentSupervisionItem {
  id: string;
  slug: string;
  display_name: string;
  role_title: string;
  department_id: string;
  department_slug: string;
  department_name: string;
  is_lead: boolean;
  is_enabled: boolean;
  phase: number;
  declared_availability: string;
  responsibilities: string[];
  assigned_missions_count: number;
  active_assignments_count: number;
  pending_incoming_requests: number;
  unread_messages_count: number;
  recent_activity: Array<Record<string, unknown>>;
}

export interface SupervisionAgentsResponse {
  active_leads: AgentSupervisionItem[];
  disabled_specialists_count: number;
  disabled_specialists_enabled_count: number;
  note: string;
}

export type VirtualAgentVisualState =
  | "AVAILABLE"
  | "PLANNING"
  | "WORKING"
  | "COLLABORATING"
  | "WAITING"
  | "PAUSED"
  | "COMPLETED"
  | "FAILED"
  | "OFFLINE"
  | "DISABLED";

export type VirtualRoomType =
  | "ceo_office"
  | "awa_office"
  | "department"
  | "collaboration_hub"
  | "meeting_room"
  | "operations_center"
  | "rd_lab";

export interface VirtualSpaceConfig {
  id: string;
  name: string;
  floor: number;
  room_type: VirtualRoomType;
  department_slug?: string | null;
  lead_slug?: string | null;
  position: { x: number; y: number; z: number };
  size: { w: number; h: number; d: number };
  accent_color: string;
  description: string;
  sub_spaces: string[];
}

export interface VirtualAgentRepresentation {
  id: string;
  slug: string;
  display_name: string;
  role_title: string;
  description: string;
  department_id: string;
  department_slug: string;
  department_name: string;
  phase: number;
  is_lead: boolean;
  is_enabled: boolean;
  is_executable: boolean;
  backend_status: string;
  declared_availability: string;
  visual_state: VirtualAgentVisualState;
  state_reason: string;
  assigned_room_id: string;
  skills: string[];
  permissions: string[];
  current_mission_id?: string | null;
  current_mission_title?: string | null;
  current_mission_status?: string | null;
  active_assignments: number;
  pending_collaborations: number;
  recent_history: Array<{
    id: string;
    event_type: string;
    summary: string;
    created_at: string;
  }>;
}

export interface VirtualDepartmentSummary {
  id: string;
  name: string;
  slug: string;
  description?: string | null;
  mission?: string | null;
  color_hex: string;
  is_operational: boolean;
  lead_agent_id?: string | null;
  lead_slug?: string | null;
  lead_name?: string | null;
  room_id: string;
  agents_total: number;
  agents_enabled: number;
  agents_disabled: number;
  missions_total: number;
  missions_active: number;
  deliverables_count: number;
}

export interface VirtualMeetingRoom {
  room_id: string;
  name: string;
  floor: number;
  status: "occupied" | "available";
  collaboration_id?: string | null;
  mission_id?: string | null;
  mission_title?: string | null;
  participants: string[];
  topic?: string | null;
  updated_at?: string | null;
}

export interface VirtualOfficeOverview {
  organization: {
    id: string;
    name: string;
    slug: string;
    vision?: string | null;
  };
  phase6_execution_locked: boolean;
  runtime_enabled: boolean;
  planning_enabled: boolean;
  skills_script_execution_enabled: boolean;
  spaces: VirtualSpaceConfig[];
  departments: VirtualDepartmentSummary[];
  agents: VirtualAgentRepresentation[];
  meeting_rooms: VirtualMeetingRoom[];
  supervision: {
    missions_total: number;
    missions_by_status: Record<string, number>;
    missions_awaiting_execution_auth: number;
    pending_collaborations: number;
    pending_governance_requests: number;
    runtime_sessions_active: number;
    outbox_pending_count: number;
    outbox_failed_count: number;
    budget_spent_usd: number;
    budget_limit_usd: number;
    enabled_leads: number;
    disabled_specialists: number;
  };
  counts_by_visual_state: Record<string, number>;
  recent_events: EventEnvelope[];
  awa_summary: {
    agent_id?: string | null;
    visual_state: VirtualAgentVisualState;
    proposed_drafts_count: number;
    pending_governance_requests: number;
    coordinated_missions_count: number;
  };
}

export interface VirtualAgentDetailResponse {
  agent: VirtualAgentRepresentation;
  current_mission: {
    id: string;
    title: string;
    objective: string;
    status: string;
    priority: string;
    execution_readiness: string;
  } | null;
  deliverables: Array<{
    id: string;
    title: string;
    deliverable_type: string;
    validation_status: string;
    created_at: string;
  }>;
  communications: Array<{
    id: string;
    message_type: string;
    content: string;
    is_read: boolean;
    created_at: string;
  }>;
  collaborations: Array<{
    id: string;
    status: string;
    request_message: string;
    mission_id?: string | null;
    updated_at: string;
  }>;
  history: Array<{
    id: string;
    event_type: string;
    summary: string;
    created_at: string;
  }>;
}

export interface VirtualOfficeActivityResponse {
  events: Array<{
    id: string;
    sequence_id: number;
    type: string;
    aggregate_type: string;
    aggregate_id: string;
    created_at: string;
  }>;
  collaborations: Array<{
    id: string;
    status: string;
    mission_id?: string | null;
    request_message: string;
    updated_at: string;
  }>;
  deliverables: Array<{
    id: string;
    mission_id: string;
    title: string;
    deliverable_type: string;
    validation_status: string;
    created_at: string;
  }>;
  outbox_pending_count: number;
  outbox_failed_count: number;
}

export interface MissionApprovalBindingResponse {
  mission_id: string;
  plan_version: number;
  plan_checksum: string;
  approved_by_user_id: string | null;
  approved_at: string | null;
  execution_readiness: string;
  valid: boolean;
  reasons: string[];
}

export interface MissionDeliverable {
  id: string;
  organization_id: string;
  mission_id: string;
  produced_by_agent_id: string | null;
  deliverable_type:
    | "file"
    | "report"
    | "analysis"
    | "document"
    | "structured_result"
    | "resource_ref"
    | string;
  title: string;
  content_summary: string;
  resource_uri: string | null;
  payload_json: Record<string, unknown>;
  sha256_digest: string | null;
  validation_status: "pending" | "pending_validation" | "validated" | "rejected" | string;
  validated_by_user_id: string | null;
  validated_at: string | null;
  created_at: string;
}

export interface DeliverableStorageMeta {
  backend: "local_rclone" | string;
  relative_path: string;
  metadata_relative_path?: string;
  rclone_remote_path?: string | null;
  size_bytes?: number;
  content_type?: string;
  sync_status: "synced" | "local_only" | "sync_failed" | "disabled" | string;
  sync_error?: string | null;
  synced_at?: string | null;
}

export interface DriveStorageStatusResponse {
  backend: "disabled" | "local_rclone";
  local_root: string;
  local_root_exists: boolean;
  local_root_writable: boolean;
  rclone_available: boolean;
  rclone_sync_enabled: boolean;
  rclone_remote_name: string;
  rclone_remote: string;
  max_file_bytes: number;
  api_upload_max_bytes: number;
  sync_mode: string;
}

export interface DeliverableSyncResponse {
  deliverable_id: string;
  sync_status: string;
  sync_error?: string | null;
  synced_at?: string | null;
  rclone_remote_path?: string | null;
}

export interface ExecutionPrepareResponse {
  mission_id: string;
  organization_id: string;
  plan_version: number;
  plan_checksum: string;
  execution_readiness: string;
  runtime_enabled: boolean;
  auto_execution_enabled: boolean;
  wave_count: number;
  waves: Array<Record<string, unknown>>;
  prepared_session_ids: string[];
  blocked_missions: string[];
}

export interface SkillSimulationResponse {
  id: string;
  organization_id: string;
  mission_id: string | null;
  skill_id: string;
  agent_id: string | null;
  skill_slug: string;
  skill_version: string;
  sha256_hash: string;
  granted_permissions: string[];
  status: string;
  is_simulated: boolean;
  result_summary: string;
  error_message: string | null;
  executed_at: string;
}

export interface OutboxEntry {
  id: string;
  event_id: string;
  sequence_id: number;
  organization_id: string | null;
  channel: string;
  idempotency_key: string;
  status: "pending" | "published" | "failed" | string;
  attempts: number;
  max_attempts: number;
  next_attempt_at: string;
  last_error: string | null;
  published_at: string | null;
  failed_at: string | null;
  created_at: string;
}

export interface OutboxMetrics {
  pending_count: number;
  published_count: number;
  failed_count: number;
  oldest_pending_age_seconds: number;
  counters: Record<string, unknown>;
}

export interface OutboxPendingResponse {
  items: OutboxEntry[];
}

export interface OutboxRequeueResponse {
  requeued: boolean;
  entry: OutboxEntry;
}

export interface RuntimeSessionSummary {
  id: string;
  runtime_name: string;
  adapter_kind: string;
  is_simulated: boolean;
  binary_path: string | null;
  external_session_id: string | null;
  mission_id: string | null;
  conversation_id: string | null;
  agent_slug: string;
  workspace_path: string;
  status: string;
  sandbox_enabled: boolean;
  tool_permission_mode: string;
  observed_permission_mode: string | null;
  usage_stats: Record<string, unknown>;
  result_summary: string;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExecutionRecoveryResponse {
  organization_id: string;
  recovered_session_ids: string[];
  missions_needing_intervention: string[];
  pending_outbox_count: number;
  failed_outbox_count: number;
}

export interface VirtualAgentMessageItem {
  id: string;
  sender_type: "ceo" | "agent" | string;
  content: string;
  structured_payload: Record<string, unknown>;
  created_at: string;
}

export interface VirtualAgentThreadResponse {
  conversation_id: string | null;
  agent_id: string;
  agent_slug: string;
  agent_name: string;
  is_enabled: boolean;
  is_executable: boolean;
  llm_enabled: boolean;
  runtime_enabled: boolean;
  ollama_enabled?: boolean;
  ollama_model?: string | null;
  mode: string;
  messages: VirtualAgentMessageItem[];
}
