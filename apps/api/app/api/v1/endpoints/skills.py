from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.schemas.skills import (
    MissionSkillDistributionRequest,
    MissionSkillSelectionItem,
    SkillActionRequest,
    SkillDetailResponse,
    SkillDiscoveryResponse,
    SkillImportRequest,
    SkillImportResponse,
    SkillListResponse,
)
from app.services.skill_service import SkillService

router = APIRouter(prefix="/skills", tags=["skills"])


@router.get("", response_model=SkillListResponse)
async def list_skills(
    _current_user: Annotated[User, Depends(require_permission("skill:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    domain: Annotated[str | None, Query()] = None,
    risk_level: Annotated[str | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
) -> SkillListResponse:
    """List imported skills with status, domain, and risk filters."""
    service = SkillService(session=session, settings=settings)
    return await service.list_skills(
        status_filter=status_filter,
        domain=domain,
        risk_level=risk_level,
        search=search,
    )


@router.post("/discover", response_model=SkillDiscoveryResponse)
async def discover_skills(
    current_user: Annotated[User, Depends(require_permission("skill:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillDiscoveryResponse:
    """Discover allowlisted external _agy skills without executing any script."""
    service = SkillService(session=session, settings=settings)
    return await service.discover_skills(actor=current_user)


@router.post("/import", response_model=SkillImportResponse)
async def import_skills(
    payload: SkillImportRequest,
    current_user: Annotated[User, Depends(require_permission("skill:import"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillImportResponse:
    """Import allowlisted skills into quarantine with SHA-256 verification."""
    service = SkillService(session=session, settings=settings)
    return await service.import_skills(
        actor=current_user,
        slugs=payload.slugs,
        auto_analyze=payload.auto_analyze,
    )


@router.get("/missions/{mission_id}", response_model=list[MissionSkillSelectionItem])
async def list_mission_skills(
    mission_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("skill:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[MissionSkillSelectionItem]:
    """List skills selected/projected for a mission workspace."""
    service = SkillService(session=session, settings=settings)
    return await service.list_mission_skills(mission_id=mission_id, actor=current_user)


@router.post("/missions/{mission_id}/select", response_model=list[MissionSkillSelectionItem])
async def distribute_skills_to_mission(
    mission_id: uuid.UUID,
    payload: MissionSkillDistributionRequest,
    current_user: Annotated[User, Depends(require_permission("skill:distribute"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[MissionSkillSelectionItem]:
    """Project only APPROVED, SHA-256-verified skills into an isolated mission workspace."""
    service = SkillService(session=session, settings=settings)
    return await service.distribute_to_mission(
        mission_id=mission_id,
        skill_ids=payload.skill_ids,
        rationale=payload.rationale,
        actor=current_user,
    )


@router.get("/{skill_id}", response_model=SkillDetailResponse)
async def get_skill_detail(
    skill_id: uuid.UUID,
    _current_user: Annotated[User, Depends(require_permission("skill:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillDetailResponse:
    """Get full skill details, static analysis, scoring breakdown, and review history."""
    service = SkillService(session=session, settings=settings)
    return await service.get_skill_detail(skill_id=skill_id)


@router.post("/{skill_id}/analyze", response_model=SkillDetailResponse)
async def analyze_skill(
    skill_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("skill:analyze"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillDetailResponse:
    """Run static security analysis and explainable scoring on a quarantined skill."""
    service = SkillService(session=session, settings=settings)
    return await service.analyze_skill(skill_id=skill_id, actor=current_user)


@router.post("/{skill_id}/submit-review", response_model=SkillDetailResponse)
async def submit_skill_review(
    skill_id: uuid.UUID,
    payload: SkillActionRequest,
    current_user: Annotated[User, Depends(require_permission("skill:submit_review"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillDetailResponse:
    """Move a quarantined/disabled skill to PENDING_REVIEW."""
    service = SkillService(session=session, settings=settings)
    return await service.transition_status(
        skill_id=skill_id,
        target_status="PENDING_REVIEW",
        reason=payload.reason,
        actor=current_user,
    )


@router.post("/{skill_id}/approve", response_model=SkillDetailResponse)
async def approve_skill(
    skill_id: uuid.UUID,
    payload: SkillActionRequest,
    current_user: Annotated[User, Depends(require_permission("skill:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillDetailResponse:
    """CEO-only approval of a skill after SHA-256 verification."""
    service = SkillService(session=session, settings=settings)
    return await service.transition_status(
        skill_id=skill_id,
        target_status="APPROVED",
        reason=payload.reason,
        actor=current_user,
    )


@router.post("/{skill_id}/reject", response_model=SkillDetailResponse)
async def reject_skill(
    skill_id: uuid.UUID,
    payload: SkillActionRequest,
    current_user: Annotated[User, Depends(require_permission("skill:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillDetailResponse:
    """CEO-only rejection of a skill."""
    service = SkillService(session=session, settings=settings)
    return await service.transition_status(
        skill_id=skill_id,
        target_status="REJECTED",
        reason=payload.reason,
        actor=current_user,
    )


@router.post("/{skill_id}/disable", response_model=SkillDetailResponse)
async def disable_skill(
    skill_id: uuid.UUID,
    payload: SkillActionRequest,
    current_user: Annotated[User, Depends(require_permission("skill:disable"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillDetailResponse:
    """Disable an existing skill so it becomes immediately unavailable for missions."""
    service = SkillService(session=session, settings=settings)
    return await service.transition_status(
        skill_id=skill_id,
        target_status="DISABLED",
        reason=payload.reason,
        actor=current_user,
    )


@router.post("/{skill_id}/reactivate", response_model=SkillDetailResponse)
async def reactivate_skill(
    skill_id: uuid.UUID,
    payload: SkillActionRequest,
    current_user: Annotated[User, Depends(require_permission("skill:submit_review"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillDetailResponse:
    """Reactivate a DISABLED skill back into PENDING_REVIEW for explicit CEO re-approval."""
    service = SkillService(session=session, settings=settings)
    return await service.transition_status(
        skill_id=skill_id,
        target_status="PENDING_REVIEW",
        reason=payload.reason,
        actor=current_user,
    )
