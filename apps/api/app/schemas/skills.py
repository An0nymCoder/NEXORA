from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SkillStatus = Literal[
    "DISCOVERED",
    "QUARANTINED",
    "PENDING_REVIEW",
    "APPROVED",
    "REJECTED",
    "DISABLED",
]
SkillRiskLevel = Literal["low", "medium", "high", "critical"]


class SkillDiscoveredItem(BaseModel):
    slug: str
    name: str
    description: str
    domain: str
    category: str
    source_group: str
    source_relative_path: str
    canonical_source_path: str
    sha256_digest: str
    has_scripts: bool
    script_files: list[str]
    already_imported: bool = False
    current_status: SkillStatus | None = None
    source_modified_detected: bool = False


class SkillDiscoveryResponse(BaseModel):
    external_root: str
    allowlist_count: int
    discovered_count: int
    excluded_patterns: list[str]
    items: list[SkillDiscoveredItem]


class SkillImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slugs: list[str] | None = Field(default=None, max_length=100)
    auto_analyze: bool = True


class SkillImportLogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    skill_id: uuid.UUID | None
    skill_slug: str
    action: str
    status_after: str | None
    sha256_digest: str | None
    source_path: str
    actor_user_id: uuid.UUID | None
    details: dict[str, Any]
    created_at: datetime


class SkillImportResponse(BaseModel):
    imported_count: int
    updated_count: int
    rejected_count: int
    logs: list[SkillImportLogItem]


class SkillReviewHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    skill_id: uuid.UUID
    from_status: str
    to_status: str
    actor_user_id: uuid.UUID | None
    reason: str
    sha256_at_review: str | None
    risk_level_at_review: str
    created_at: datetime


class SkillSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    description: str
    domain: str
    category: str
    tags: list[str]
    source_group: str
    source_relative_path: str
    status: str
    risk_level: str
    sha256_digest: str
    source_modified_detected: bool
    has_scripts: bool
    script_files: list[str]
    unknown_metadata_fields: list[str]
    score_total: float
    score_breakdown: dict[str, Any]
    compatible_departments: list[str]
    review_reason: str
    reviewed_at: datetime | None
    imported_at: datetime | None
    last_analyzed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SkillDetailResponse(BaseModel):
    skill: SkillSummary
    declared_metadata: dict[str, Any]
    file_inventory: list[dict[str, Any]]
    static_analysis: dict[str, Any]
    instructions_excerpt: str
    review_history: list[SkillReviewHistoryItem]
    import_logs: list[SkillImportLogItem]


class SkillListResponse(BaseModel):
    items: list[SkillSummary]
    total: int
    counts_by_status: dict[str, int]
    counts_by_risk: dict[str, int]


class SkillActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=1000)


class MissionSkillDistributionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=25)
    rationale: str = Field(
        default="Sélection explicite par le CEO après validation.",
        min_length=3,
        max_length=1000,
    )


class MissionSkillSelectionItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    mission_id: uuid.UUID
    skill_id: uuid.UUID
    skill_slug: str
    skill_name: str
    skill_status: str
    risk_level: str
    sha256_verified: str
    workspace_projection_path: str
    selection_rationale: str
    score_snapshot: float
    is_active: bool
    created_at: datetime
