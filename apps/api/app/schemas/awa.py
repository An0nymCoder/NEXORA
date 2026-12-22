from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.orchestration.planner import AwaAnalysisResult, PlannedMissionDraft
from app.schemas.conversations import ConversationMessageItem
from app.schemas.missions import MissionSummary


class AwaAnalyzeRequest(BaseModel):
    """CEO request submitted to Awa's real planning engine."""

    title: str | None = Field(default=None, max_length=200)
    ceo_request: str = Field(..., min_length=3, max_length=4000)
    conversation_context: str = Field(default="", max_length=4000)
    conversation_id: uuid.UUID | None = None
    use_runtime: bool = False

    @field_validator("ceo_request")
    @classmethod
    def validate_ceo_request(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 3:
            raise ValueError("La demande CEO doit contenir au moins 3 caractères.")
        return stripped


class AwaDraftDecisionRequest(BaseModel):
    """CEO decision payload to approve or reject an Awa mission plan draft."""

    reason: str = Field(default="Décision CEO validée.", min_length=2, max_length=2000)
    project_skills_to_workspaces: bool = True


class AwaDraftUpdateRequest(BaseModel):
    """CEO-only amendment payload for an unapproved Awa mission plan draft."""

    title: str | None = Field(default=None, min_length=3, max_length=200)
    reason: str = Field(default="Ajustement CEO du brouillon.", min_length=2, max_length=2000)
    proposed_missions: list[PlannedMissionDraft] | None = Field(default=None, max_length=20)


class AwaPlanDraftSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    conversation_id: uuid.UUID | None
    source_message_id: uuid.UUID | None
    created_by_user_id: uuid.UUID
    reviewed_by_user_id: uuid.UUID | None
    title: str
    ceo_request: str
    status: str
    request_assessment: str
    planner_mode: str
    provider_name: str | None = None
    model_name: str | None = None
    turn_type: str = "new_request"
    usage_stats: dict[str, Any] = Field(default_factory=dict)
    ai_gateway_connected: bool
    runtime_used: str | None
    tool_permission_policy: str
    auto_execution_enabled: bool
    confidence_score: float
    overall_complexity: str
    targeted_departments: list[str]
    objectives: list[str]
    constraints: list[str]
    deliverables: list[str]
    missing_information: list[str]
    clarification_questions: list[str]
    sensitive_actions_detected: list[str]
    required_competencies: list[str]
    selected_approved_skills: list[dict[str, Any]]
    skill_gaps: list[str]
    created_mission_ids: list[str]
    review_reason: str
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AwaPlanDraftDetail(AwaPlanDraftSummary):
    conversation_context: str
    analysis: AwaAnalysisResult


class AwaDraftListResponse(BaseModel):
    items: list[AwaPlanDraftDetail]
    total: int
    counts_by_status: dict[str, int]


class AwaDraftApproveResponse(BaseModel):
    draft: AwaPlanDraftDetail
    created_missions: list[MissionSummary]
    projected_skills_count: int = 0
    auto_execution_triggered: bool = False


class AwaLlmStatusResponse(BaseModel):
    provider: str
    model: str
    effort: str
    default_provider: str = "antigravity"
    default_model: str = "gemini-4-hydrogen-low"
    planning_llm_enabled: bool
    ollama_planning_enabled: bool = False
    mission_runtime_enabled: bool
    retry_attempts: int
    timeout_seconds: int
    max_conversation_turns: int
    monthly_budget_usd: float = 0.0
    monthly_token_limit: int = 0
    budget_protection: str = "disabled"
    client_override_allowed: bool = False
    monthly_usage: dict[str, Any] = Field(default_factory=dict)
    available_providers: list[str]


EffortLiteral = Literal["none", "low", "medium", "high", "xhigh", "max"]


class AwaConversationCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    initial_message: str | None = Field(default=None, min_length=3, max_length=4000)
    provider: str | None = Field(default=None, min_length=2, max_length=64)
    model: str | None = Field(default=None, min_length=2, max_length=120)
    effort: EffortLiteral | None = None
    generate_plan: bool = False


class AwaConversationMessageRequest(BaseModel):
    content: str = Field(..., min_length=3, max_length=4000)
    provider: str | None = Field(default=None, min_length=2, max_length=64)
    model: str | None = Field(default=None, min_length=2, max_length=120)
    effort: EffortLiteral | None = None
    generate_plan: bool = False


class AwaConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    status: str
    context_summary: str
    analysis_state: str
    identified_objectives: list[str]
    identified_constraints: list[str]
    missing_information: list[str]
    planning_context: dict[str, Any]
    message_count: int = 0
    drafts_count: int = 0
    created_at: datetime
    updated_at: datetime


class AwaConversationDetailResponse(BaseModel):
    conversation: AwaConversationSummary
    messages: list[ConversationMessageItem]
    drafts: list[AwaPlanDraftDetail]
