from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.database.models.mission import MissionDeliverable
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.identity.permissions import require_permission
from app.modules.phase5.access import accessible_organization_ids
from app.modules.skills.execution_engine import SkillExecutionEngine
from app.modules.storage.drive_storage import LocalRcloneDriveStorage
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.execution import (
    DeliverableCreateRequest,
    DeliverableRead,
    DeliverableStoreRequest,
    DeliverableSyncResponse,
    DeliverableValidateRequest,
    DriveStorageStatusResponse,
    ExecutionPrepareResponse,
    MissionApprovalBindingResponse,
    SkillExecutionRead,
    SkillExecutionVerifyRequest,
)
from app.services.execution_engine_service import ExecutionEngineService
from app.services.recovery_service import RecoveryService

router = APIRouter(prefix="/execution", tags=["execution"])


async def _resolve_org_id(session: AsyncSession, user: User) -> uuid.UUID:
    allowed = await accessible_organization_ids(session, user)
    if allowed is not None:
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Aucune organisation accessible pour cet utilisateur.",
            )
        return next(iter(allowed))
    org = await OrganizationRepository(session).get_organization_by_slug("nexora")
    if org is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Organisation introuvable."
        )
    return org.id


@router.post("/missions/{mission_id}/approve", response_model=MissionApprovalBindingResponse)
async def bind_mission_ceo_approval(
    mission_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MissionApprovalBindingResponse:
    org_id = await _resolve_org_id(session, current_user)
    svc = ExecutionEngineService(session=session, settings=settings)
    mission = await svc.bind_ceo_approval(
        mission_id=mission_id, actor=current_user, organization_id=org_id
    )
    ok, reasons, checksum = await svc.verify_ceo_approval(
        mission_id=mission_id, organization_id=org_id
    )
    await session.commit()
    return MissionApprovalBindingResponse(
        mission_id=mission.id,
        plan_version=mission.plan_version,
        plan_checksum=checksum,
        approved_by_user_id=mission.approved_by_user_id,
        approved_at=mission.approved_at,
        execution_readiness=mission.execution_readiness,
        valid=ok,
        reasons=reasons,
    )


@router.post("/missions/{mission_id}/prepare", response_model=ExecutionPrepareResponse)
async def prepare_mission_execution_endpoint(
    mission_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("orchestration:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ExecutionPrepareResponse:
    org_id = await _resolve_org_id(session, current_user)
    svc = ExecutionEngineService(session=session, settings=settings)
    result = await svc.prepare_mission_execution(
        mission_id=mission_id, actor=current_user, organization_id=org_id
    )
    await session.commit()
    return ExecutionPrepareResponse(**result)


@router.post("/missions/{mission_id}/authorize")
async def authorize_real_execution_endpoint(
    mission_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    org_id = await _resolve_org_id(session, current_user)
    svc = ExecutionEngineService(session=session, settings=settings)
    await svc.authorize_real_execution(
        mission_id=mission_id, actor=current_user, organization_id=org_id
    )
    await session.commit()
    return {"authorized": True, "mission_id": str(mission_id)}


@router.post("/missions/{mission_id}/cancel-preparation")
async def cancel_mission_preparation_endpoint(
    mission_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    org_id = await _resolve_org_id(session, current_user)
    svc = ExecutionEngineService(session=session, settings=settings)
    mission = await svc.cancel_preparation(
        mission_id=mission_id, actor=current_user, organization_id=org_id
    )
    await session.commit()
    return {
        "mission_id": str(mission.id),
        "execution_readiness": mission.execution_readiness,
    }


@router.get("/missions/{mission_id}/deliverables", response_model=list[DeliverableRead])
async def list_mission_deliverables(
    mission_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("mission:read"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[DeliverableRead]:
    org_id = await _resolve_org_id(session, current_user)
    rows = list(
        (
            await session.execute(
                select(MissionDeliverable)
                .where(
                    MissionDeliverable.mission_id == mission_id,
                    MissionDeliverable.organization_id == org_id,
                )
                .order_by(MissionDeliverable.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [DeliverableRead.model_validate(r) for r in rows]


@router.post("/missions/{mission_id}/deliverables", response_model=DeliverableRead)
async def create_mission_deliverable(
    mission_id: uuid.UUID,
    payload: DeliverableCreateRequest,
    current_user: Annotated[User, Depends(require_permission("mission:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DeliverableRead:
    org_id = await _resolve_org_id(session, current_user)
    svc = ExecutionEngineService(session=session, settings=settings)
    item = await svc.register_deliverable(
        mission_id=mission_id,
        organization_id=org_id,
        deliverable_type=payload.deliverable_type,
        title=payload.title,
        content_summary=payload.content_summary,
        resource_uri=payload.resource_uri,
        payload_json=payload.payload_json,
        produced_by_agent_id=payload.produced_by_agent_id,
    )
    await session.commit()
    return DeliverableRead.model_validate(item)


@router.get("/storage/status", response_model=DriveStorageStatusResponse)
async def get_drive_storage_status(
    _current_user: Annotated[User, Depends(require_permission("mission:read"))],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DriveStorageStatusResponse:
    """Read-only status of local NexoraDoc + non-destructive rclone Drive storage."""
    storage = LocalRcloneDriveStorage.from_settings(settings)
    info = storage.get_read_only_status()
    return DriveStorageStatusResponse(
        **info,
        api_upload_max_bytes=settings.DRIVE_API_UPLOAD_MAX_BYTES,
    )


@router.post("/missions/{mission_id}/deliverables/store", response_model=DeliverableRead)
async def store_mission_deliverable(
    mission_id: uuid.UUID,
    payload: DeliverableStoreRequest,
    current_user: Annotated[User, Depends(require_permission("mission:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DeliverableRead:
    org_id = await _resolve_org_id(session, current_user)
    svc = ExecutionEngineService(session=session, settings=settings)
    item = await svc.store_deliverable_file(
        mission_id=mission_id,
        organization_id=org_id,
        actor=current_user,
        deliverable_type=payload.deliverable_type,
        title=payload.title,
        filename=payload.filename,
        content_text=payload.content_text,
        content_base64=payload.content_base64,
        content_type=payload.content_type,
        content_summary=payload.content_summary,
        produced_by_agent_id=payload.produced_by_agent_id,
        sync_now=payload.sync_now,
    )
    await session.commit()
    return DeliverableRead.model_validate(item)


@router.post("/deliverables/{deliverable_id}/sync-drive", response_model=DeliverableSyncResponse)
async def sync_deliverable_drive_endpoint(
    deliverable_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_permission("mission:write"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DeliverableSyncResponse:
    org_id = await _resolve_org_id(session, current_user)
    svc = ExecutionEngineService(session=session, settings=settings)
    result = await svc.sync_deliverable_to_drive(
        deliverable_id=deliverable_id,
        organization_id=org_id,
        actor=current_user,
    )
    await session.commit()
    return DeliverableSyncResponse(**result)


@router.post("/deliverables/{deliverable_id}/validate", response_model=DeliverableRead)
async def validate_mission_deliverable(
    deliverable_id: uuid.UUID,
    payload: DeliverableValidateRequest,
    current_user: Annotated[User, Depends(require_permission("governance:approve"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DeliverableRead:
    org_id = await _resolve_org_id(session, current_user)
    svc = ExecutionEngineService(session=session, settings=settings)
    item = await svc.validate_deliverable(
        deliverable_id=deliverable_id,
        organization_id=org_id,
        actor=current_user,
        decision=payload.decision,
    )
    await session.commit()
    return DeliverableRead.model_validate(item)


@router.post("/skills/simulate", response_model=SkillExecutionRead)
async def simulate_skill_execution_endpoint(
    payload: SkillExecutionVerifyRequest,
    current_user: Annotated[User, Depends(require_permission("skill:distribute"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SkillExecutionRead:
    org_id = await _resolve_org_id(session, current_user)
    engine = SkillExecutionEngine(session=session, settings=settings)
    trace = await engine.prepare_and_record_execution(
        organization_id=org_id,
        skill_id=payload.skill_id,
        agent_id=payload.agent_id,
        mission_id=payload.mission_id,
        requested_permissions=payload.requested_permissions,
        arguments=payload.arguments,
        simulate=payload.simulate,
    )
    await session.commit()
    return SkillExecutionRead.model_validate(trace)


@router.post("/recovery/reconcile")
async def reconcile_recovery_endpoint(
    current_user: Annotated[User, Depends(require_permission("execution:recover"))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    org_id = await _resolve_org_id(session, current_user)
    report = await RecoveryService(session=session).reconcile_after_restart(
        organization_id=org_id
    )
    await session.commit()
    return report
