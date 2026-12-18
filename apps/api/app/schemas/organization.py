from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DepartmentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    mission: str
    color_hex: str
    is_operational: bool
    active_agents_count: int = 0
    planned_agents_count: int = 0


class AgentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    display_name: str
    role_title: str
    department_slug: str
    department_name: str
    department_color: str
    mission: str
    responsibilities: list[str]
    phase: int
    is_lead: bool
    is_enabled: bool
    is_executable: bool
    status: str
    reports_to_slug: str | None


class OrganizationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    vision: str
    status: str
    created_at: datetime


class OrganizationOverviewResponse(BaseModel):
    organization: OrganizationSummary | None
    departments: list[DepartmentSummary]
    phase_1_leads: list[AgentSummary]
    phase_2_specialists_count: int
    phase_2_enabled_count: int
    active_missions_count: int | None = None
    pending_approvals_count: int | None = None
