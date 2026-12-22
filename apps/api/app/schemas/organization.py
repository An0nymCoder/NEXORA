from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DepartmentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    mission: str
    color_hex: str
    is_operational: bool
    lead_slug: str | None = None
    lead_name: str | None = None
    active_agents_count: int = 0
    planned_agents_count: int = 0


class AgentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    display_name: str
    role_title: str
    department_id: uuid.UUID
    department_slug: str
    department_name: str
    department_color: str
    department_is_operational: bool = True
    mission: str
    responsibilities: list[str]
    exclusions: list[str] = []
    governance_rules: dict[str, Any] = {}
    ai_routing: dict[str, Any] = {}
    phase: int
    is_lead: bool
    is_enabled: bool
    is_executable: bool
    status: str
    reports_to_slug: str | None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class OrganizationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    vision: str
    status: str
    created_at: datetime
    updated_at: datetime | None = None


class OrganizationOverviewResponse(BaseModel):
    organization: OrganizationSummary | None
    departments: list[DepartmentSummary]
    phase_1_leads: list[AgentSummary]
    phase_2_specialists: list[AgentSummary] = []
    phase_2_specialists_count: int
    phase_2_enabled_count: int
    active_missions_count: int | None = None
    pending_approvals_count: int | None = None


class OrganizationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=150)
    vision: str | None = Field(default=None, min_length=5, max_length=2000)


class DepartmentDetailResponse(BaseModel):
    department: DepartmentSummary
    lead: AgentSummary | None
    agents: list[AgentSummary]


class DepartmentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=120)
    mission: str | None = Field(default=None, min_length=5, max_length=2000)
    color_hex: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class AgentUpdateRequest(BaseModel):
    """Editable non-governance metadata for Phase 2 administration."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    role_title: str | None = Field(default=None, min_length=2, max_length=150)
    mission: str | None = Field(default=None, min_length=5, max_length=2000)
    responsibilities: list[str] | None = Field(default=None, max_length=25)
    # Explicit optional fields validated/rejected strictly if an attempt tries to bypass governance
    is_enabled: bool | None = None
    is_executable: bool | None = None
    status: str | None = None
    exclusions: list[str] | None = None
    governance_rules: dict[str, Any] | None = None

    @field_validator("responsibilities")
    @classmethod
    def validate_responsibilities(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [item.strip() for item in value if item.strip()]
        if not cleaned:
            raise ValueError("La liste des responsabilités ne peut pas être vide.")
        return cleaned
