from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException
from phase5_utils import ceo_headers, create_mission
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.audit_log import AuditLog
from app.database.models.mission import Mission
from app.database.models.user import User
from app.database.session import get_session_factory
from app.repositories.audit_repository import AuditRepository
from app.schemas.phase5 import AssignmentCreateRequest, AssignmentReassignRequest
from app.services.delegation_service import DelegationService


@pytest.mark.asyncio
async def test_anom02_target_denied_does_not_commit_unrelated_session_changes(
    api_client,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(
        api_client,
        headers,
        title=f"ANOM02 TX {uuid.uuid4().hex[:6]}",
        department_slug="development",
        assigned_agent_slug="moussa",
    )
    mission_uuid = uuid.UUID(mission["id"])
    original_desc = mission["description"]
    dirty_desc = "UNCOMMITTED_DIRTY_CHANGE_MUST_NOT_PERSIST"

    factory = get_session_factory()
    async with factory() as session:
        ceo = (
            await session.execute(
                select(User).where(User.email == configured_test_env["CEO_EMAIL"])
            )
        ).scalar_one()
        ceo_id = ceo.id
        m_row = (
            await session.execute(select(Mission).where(Mission.id == mission_uuid))
        ).scalar_one()
        # Simulate unrelated pending modification in caller's transaction
        m_row.description = dirty_desc
        await session.flush()

        svc = DelegationService(session, get_settings())
        with pytest.raises(HTTPException) as exc_info:
            await svc.assign(
                payload=AssignmentCreateRequest(
                    mission_id=mission_uuid,
                    agent_slug="software-developer",
                    reason="Test ANOM-02 isolated audit",
                ),
                actor=ceo,
            )
        assert exc_info.value.status_code == 403
        # Caller rolls back after catching the error
        await session.rollback()

    # Verify in a fresh session: dirty change was NOT committed, audit log WAS persisted
    async with factory() as check_session:
        persisted_mission = (
            await check_session.execute(select(Mission).where(Mission.id == mission_uuid))
        ).scalar_one()
        assert persisted_mission.description == original_desc, (
            "Premature commit detected: unrelated mission.description was persisted!"
        )
        audits = list(
            (
                await check_session.execute(
                    select(AuditLog).where(
                        AuditLog.action == "delegation.target.denied",
                        AuditLog.status == "denied",
                    )
                )
            ).scalars().all()
        )
        matching = [a for a in audits if a.details.get("mission_id") == str(mission_uuid)]
        assert len(matching) >= 1
        assert matching[-1].actor_user_id == ceo_id


@pytest.mark.asyncio
async def test_anom02_reassignment_denied_does_not_commit_unrelated_session_changes(
    api_client,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(
        api_client,
        headers,
        title=f"ANOM02 Reassign {uuid.uuid4().hex[:6]}",
        department_slug="development",
        assigned_agent_slug="moussa",
    )
    mission_uuid = uuid.UUID(mission["id"])
    original_desc = mission["description"]
    dirty_desc = "UNCOMMITTED_REASSIGN_DIRTY_CHANGE"

    factory = get_session_factory()
    async with factory() as session:
        ceo = (
            await session.execute(
                select(User).where(User.email == configured_test_env["CEO_EMAIL"])
            )
        ).scalar_one()
        m_row = (
            await session.execute(select(Mission).where(Mission.id == mission_uuid))
        ).scalar_one()
        m_row.description = dirty_desc
        await session.flush()

        svc = DelegationService(session, get_settings())
        with pytest.raises(HTTPException) as exc_info:
            await svc.reassign(
                mission_id=mission_uuid,
                payload=AssignmentReassignRequest(
                    agent_slug="fatou",
                    reason="Cross-dept without CEO approval",
                    ceo_approved=False,
                ),
                actor=ceo,
            )
        assert exc_info.value.status_code == 403
        await session.rollback()

    async with factory() as check_session:
        persisted_mission = (
            await check_session.execute(select(Mission).where(Mission.id == mission_uuid))
        ).scalar_one()
        assert persisted_mission.description == original_desc, (
            "Premature commit detected during reassign denial!"
        )
        audits = list(
            (
                await check_session.execute(
                    select(AuditLog).where(
                        AuditLog.action == "delegation.reassignment.denied",
                        AuditLog.target_id == str(mission_uuid),
                    )
                )
            ).scalars().all()
        )
        assert len(audits) >= 1


@pytest.mark.asyncio
async def test_anom02_audit_failure_still_denies_with_403_and_preserves_rollback(
    api_client,
    configured_test_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(
        api_client,
        headers,
        title=f"ANOM02 AuditFail {uuid.uuid4().hex[:6]}",
        department_slug="development",
        assigned_agent_slug="moussa",
    )
    mission_uuid = uuid.UUID(mission["id"])
    original_desc = mission["description"]

    async def broken_record(self, *args, **kwargs):
        raise RuntimeError("Simulated audit DB outage")

    monkeypatch.setattr(AuditRepository, "record", broken_record)

    factory = get_session_factory()
    async with factory() as session:
        ceo = (
            await session.execute(
                select(User).where(User.email == configured_test_env["CEO_EMAIL"])
            )
        ).scalar_one()
        m_row = (
            await session.execute(select(Mission).where(Mission.id == mission_uuid))
        ).scalar_one()
        m_row.description = "DIRTY_UNDER_AUDIT_FAILURE"
        await session.flush()

        svc = DelegationService(session, get_settings())
        with pytest.raises(HTTPException) as exc_info:
            await svc.assign(
                payload=AssignmentCreateRequest(
                    mission_id=mission_uuid,
                    agent_slug="software-developer",
                    reason="Test audit failure resilience",
                ),
                actor=ceo,
            )
        assert exc_info.value.status_code == 403
        await session.rollback()

    async with factory() as check_session:
        persisted = (
            await check_session.execute(select(Mission).where(Mission.id == mission_uuid))
        ).scalar_one()
        assert persisted.description == original_desc
