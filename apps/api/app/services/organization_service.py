from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.organization_repository import OrganizationRepository
from app.schemas.organization import (
    AgentSummary,
    DepartmentSummary,
    OrganizationOverviewResponse,
    OrganizationSummary,
)


class OrganizationService:
    """Read-only organization, department, and agent roster queries for Phase 1."""

    def __init__(self, session: AsyncSession) -> None:
        self.repo = OrganizationRepository(session)

    async def get_overview(self) -> OrganizationOverviewResponse:
        org = await self.repo.get_organization_by_slug("nexora")
        if org is None:
            return OrganizationOverviewResponse(
                organization=None,
                departments=[],
                phase_1_leads=[],
                phase_2_specialists_count=0,
                phase_2_enabled_count=0,
                active_missions_count=None,
                pending_approvals_count=None,
            )

        departments = await self.repo.list_departments(org.id)
        agents = await self.repo.list_agents(org.id)

        dept_map = {d.id: d for d in departments}
        active_by_dept: dict = {d.id: 0 for d in departments}
        planned_by_dept: dict = {d.id: 0 for d in departments}

        phase_1_leads: list[AgentSummary] = []
        phase_2_count = 0
        phase_2_enabled = 0

        for ag in agents:
            if ag.is_enabled:
                active_by_dept[ag.department_id] = active_by_dept.get(ag.department_id, 0) + 1
            else:
                planned_by_dept[ag.department_id] = planned_by_dept.get(ag.department_id, 0) + 1

            if ag.phase == 1 and ag.is_lead:
                dept = dept_map[ag.department_id]
                phase_1_leads.append(
                    AgentSummary(
                        id=ag.id,
                        slug=ag.slug,
                        display_name=ag.display_name,
                        role_title=ag.role_title,
                        department_slug=dept.slug,
                        department_name=dept.name,
                        department_color=dept.color_hex,
                        mission=ag.mission,
                        responsibilities=list(ag.responsibilities or []),
                        phase=ag.phase,
                        is_lead=ag.is_lead,
                        is_enabled=ag.is_enabled,
                        is_executable=ag.is_executable,
                        status=ag.status,
                        reports_to_slug=ag.reports_to_slug,
                    )
                )
            elif ag.phase == 2:
                phase_2_count += 1
                if ag.is_enabled:
                    phase_2_enabled += 1

        dept_summaries = [
            DepartmentSummary(
                id=d.id,
                slug=d.slug,
                name=d.name,
                mission=d.mission,
                color_hex=d.color_hex,
                is_operational=d.is_operational,
                active_agents_count=active_by_dept.get(d.id, 0),
                planned_agents_count=planned_by_dept.get(d.id, 0),
            )
            for d in departments
        ]

        return OrganizationOverviewResponse(
            organization=OrganizationSummary.model_validate(org),
            departments=dept_summaries,
            phase_1_leads=phase_1_leads,
            phase_2_specialists_count=phase_2_count,
            phase_2_enabled_count=phase_2_enabled,
            # Explicitly null in Phase 1: mission/approval engines are not built yet.
            active_missions_count=None,
            pending_approvals_count=None,
        )
