from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.agent import Agent
from app.database.models.department import Department
from app.database.models.mission import Mission, MissionDependency
from app.database.models.organization import Organization
from app.database.models.runtime_session import RuntimeSession
from app.database.models.skill import Skill
from app.database.models.user import User
from app.database.session import get_session_factory
from app.modules.runtime.lifecycle import (
    TERMINAL_RUNTIME_STATES,
    ResourceLimits,
    RuntimeLifecycleError,
    validate_runtime_transition,
)
from app.modules.runtime.process_supervisor import ProcessSupervisor
from app.modules.runtime.runtime_manager import RuntimeManager
from app.modules.runtime.security import RuntimeSecurityError
from app.modules.skills.execution_engine import (
    SkillExecutionEngine,
    SkillExecutionSecurityError,
)
from app.services.execution_engine_service import ExecutionEngineError, ExecutionEngineService
from app.services.recovery_service import RecoveryService


def test_runtime_lifecycle_transitions_and_terminal_lock() -> None:
    assert validate_runtime_transition("CREATED", "VALIDATING") == "VALIDATING"
    assert validate_runtime_transition("VALIDATING", "READY") == "READY"
    assert validate_runtime_transition("READY", "STARTING") == "STARTING"
    assert validate_runtime_transition("STARTING", "RUNNING") == "RUNNING"
    assert validate_runtime_transition("RUNNING", "PAUSED") == "PAUSED"
    assert validate_runtime_transition("PAUSED", "RUNNING") == "RUNNING"
    assert validate_runtime_transition("RUNNING", "COMPLETED") == "COMPLETED"

    for term in TERMINAL_RUNTIME_STATES:
        with pytest.raises(RuntimeLifecycleError):
            validate_runtime_transition(term, "RUNNING")


def test_process_supervisor_limits_and_orphan_detection() -> None:
    sup = ProcessSupervisor()
    sid = uuid.uuid4()
    org_id = uuid.uuid4()
    limits = ResourceLimits(
        max_duration_seconds=10,
        max_memory_mb=128,
        max_processes=4,
        max_output_bytes=100,
        max_retries=1,
        max_budget_usd=1.0,
        max_idle_seconds=5,
    )
    sup.register(
        session_id=sid,
        organization_id=org_id,
        agent_slug="awa",
        limits=limits,
        is_simulated=True,
    )
    sup.transition(sid, "VALIDATING")
    sup.transition(sid, "READY")
    sup.transition(sid, "STARTING")
    sup.transition(sid, "RUNNING")

    # Exceed output bytes
    violations = sup.record_output(sid, 150)
    assert "max_output_bytes_exceeded" in violations
    health = sup.check_health(sid)
    assert health["status"] == "FAILED"

    # Timeout detection on another session
    sid2 = uuid.uuid4()
    sup.register(session_id=sid2, organization_id=org_id, agent_slug="moussa", limits=limits)
    sup.transition(sid2, "VALIDATING")
    sup.transition(sid2, "READY")
    sup.transition(sid2, "STARTING")
    sup.transition(sid2, "RUNNING")
    rec2 = sup.get(sid2)
    assert rec2 is not None and rec2.started_at is not None
    future = rec2.started_at + timedelta(seconds=20)
    health2 = sup.check_health(sid2, now=future)
    assert "max_duration_exceeded" in health2["violations"]
    assert health2["status"] == "TIMED_OUT"

    # Orphan detection for non-simulated terminal process still alive
    sid3 = uuid.uuid4()
    sup.register(
        session_id=sid3,
        organization_id=org_id,
        agent_slug="moussa",
        limits=limits,
        is_simulated=False,
    )
    sup.attach_pid(sid3, pid=999999)
    sup.transition(sid3, "TERMINATED")
    orphans = sup.detect_orphans(active_pids={999999})
    assert sid3 in orphans


@pytest.mark.asyncio
async def test_runtime_manager_lifecycle_and_real_execution_block(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        ceo = (
            await session.execute(
                select(User).where(User.email == configured_test_env["CEO_EMAIL"])
            )
        ).scalar_one()

        rm = RuntimeManager(session=session, settings=settings)
        # Real session must be rejected when ANTIGRAVITY_RUNTIME_ENABLED=false
        real_ctx = await rm.prepare_session(
            organization_id=org.id,
            agent_slug="awa",
            started_by_user_id=ceo.id,
            is_simulated=False,
        )
        with pytest.raises(RuntimeSecurityError):
            await rm.validate_session(real_ctx.session_record.id)

        # Simulated session lifecycle
        sim_ctx = await rm.prepare_session(
            organization_id=org.id,
            agent_slug="awa",
            started_by_user_id=ceo.id,
            is_simulated=True,
        )
        await rm.validate_session(sim_ctx.session_record.id)
        started = await rm.start_agent(sim_ctx.session_record.id)
        assert started.lifecycle_state == "RUNNING"

        paused = await rm.pause_agent(sim_ctx.session_record.id)
        assert paused.lifecycle_state == "PAUSED"

        resumed = await rm.resume_agent(sim_ctx.session_record.id)
        assert resumed.lifecycle_state == "RUNNING"

        terminated = await rm.terminate_agent(sim_ctx.session_record.id, cancelled=True)
        assert terminated.lifecycle_state == "CANCELLED"

        assert await rm.cleanup_session(sim_ctx.session_record.id, remove_workspace=True) is True
        await session.commit()


@pytest.mark.asyncio
async def test_execution_engine_approval_versioning_dag_and_deliverables(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        ceo = (
            await session.execute(
                select(User).where(User.email == configured_test_env["CEO_EMAIL"])
            )
        ).scalar_one()
        awa = (
            await session.execute(
                select(Agent).where(Agent.organization_id == org.id, Agent.slug == "awa")
            )
        ).scalar_one()
        moussa = (
            await session.execute(
                select(Agent).where(Agent.organization_id == org.id, Agent.slug == "moussa")
            )
        ).scalar_one()
        dept = (
            await session.execute(select(Department).where(Department.id == awa.department_id))
        ).scalar_one()

        root = Mission(
            organization_id=org.id,
            department_id=dept.id,
            assigned_agent_id=awa.id,
            created_by_user_id=ceo.id,
            title="Mission Root Phase 6",
            objective="Orchestrer le test DAG",
            original_ceo_request="Tester Phase 6",
            status="queued",
        )
        session.add(root)
        await session.flush()

        sub1 = Mission(
            organization_id=org.id,
            parent_mission_id=root.id,
            department_id=moussa.department_id,
            assigned_agent_id=moussa.id,
            created_by_user_id=ceo.id,
            title="Sous-tâche 1 (échec amont)",
            objective="Simuler échec amont",
            original_ceo_request="Tester Phase 6",
            status="failed",
        )
        sub2 = Mission(
            organization_id=org.id,
            parent_mission_id=root.id,
            department_id=moussa.department_id,
            assigned_agent_id=moussa.id,
            created_by_user_id=ceo.id,
            title="Sous-tâche 2 (dépendante)",
            objective="Doit être bloquée",
            original_ceo_request="Tester Phase 6",
            status="queued",
        )
        session.add_all([sub1, sub2])
        await session.flush()
        session.add(MissionDependency(mission_id=sub2.id, depends_on_mission_id=sub1.id))
        await session.flush()

        engine = ExecutionEngineService(session=session, settings=settings)
        await engine.bind_ceo_approval(mission_id=root.id, actor=ceo, organization_id=org.id)
        ok, reasons, _ = await engine.verify_ceo_approval(
            mission_id=root.id, organization_id=org.id
        )
        assert ok is True
        assert reasons == []

        # Mutate plan -> invalidates approval
        root.objective = "Objectif modifié sans ré-approbation"
        await session.flush()
        ok_after, reasons_after, _ = await engine.verify_ceo_approval(
            mission_id=root.id, organization_id=org.id
        )
        assert ok_after is False
        assert "plan_modified_since_approval" in reasons_after
        assert root.plan_version == 2

        # Re-bind approval and prepare execution
        await engine.bind_ceo_approval(mission_id=root.id, actor=ceo, organization_id=org.id)
        prep = await engine.prepare_mission_execution(
            mission_id=root.id, actor=ceo, organization_id=org.id
        )
        assert prep["execution_readiness"] == "awaiting_execution_auth"
        assert prep["auto_execution_enabled"] is False
        assert sub2.id in prep["blocked_missions"]

        # Real execution authorization must remain blocked
        with pytest.raises(ExecutionEngineError):
            await engine.authorize_real_execution(
                mission_id=root.id, actor=ceo, organization_id=org.id
            )

        # Deliverable starts pending_validation and requires explicit validation
        deliv = await engine.register_deliverable(
            mission_id=root.id,
            organization_id=org.id,
            deliverable_type="report",
            title="Rapport technique",
            payload_json={"ok": True},
            produced_by_agent_id=awa.id,
        )
        assert deliv.validation_status == "pending_validation"
        validated = await engine.validate_deliverable(
            deliverable_id=deliv.id,
            organization_id=org.id,
            actor=ceo,
            decision="validated",
        )
        assert validated.validation_status == "validated"
        await session.commit()


@pytest.mark.asyncio
async def test_skill_execution_engine_security_and_traceability(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    from types import SimpleNamespace

    import app.modules.skills.execution_engine as skill_exec_mod
    from app.modules.skills.importer import compute_directory_sha256

    monkeypatch.setattr(
        skill_exec_mod,
        "load_allowlist_entries",
        lambda **_: [SimpleNamespace(slug="safe-audit-skill-test")],
    )
    q_root = tmp_path / "quarantine"
    q_dir = q_root / "safe-audit-skill-test"
    q_dir.mkdir(parents=True)
    (q_dir / "SKILL.md").write_text("# Safe Audit Skill\n", encoding="utf-8")
    real_digest, _, _, _ = compute_directory_sha256(q_dir, root_boundary=q_root)

    settings = get_settings().model_copy(update={"SKILLS_QUARANTINE_ROOT": str(q_root)})
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        awa = (
            await session.execute(
                select(Agent).where(Agent.organization_id == org.id, Agent.slug == "awa")
            )
        ).scalar_one()
        awa.allowed_tools = ["read_file"]

        skill = Skill(
            organization_id=org.id,
            slug="safe-audit-skill-test",
            name="Safe Audit",
            description="Test skill",
            domain="audit",
            category="security",
            source_group="test",
            source_relative_path="test/safe",
            canonical_source_path="/tmp/safe",
            quarantine_path=str(q_dir),
            status="APPROVED",
            risk_level="low",
            sha256_digest=real_digest,
            declared_metadata={"version": "1.2.0", "permissions": ["read_file"]},
        )
        session.add(skill)
        await session.flush()

        engine = SkillExecutionEngine(session=session, settings=settings)

        # Real execution blocked
        with pytest.raises(SkillExecutionSecurityError):
            await engine.prepare_and_record_execution(
                organization_id=org.id,
                skill_id=skill.id,
                agent_id=awa.id,
                simulate=False,
            )

        # Path traversal blocked
        with pytest.raises(SkillExecutionSecurityError):
            await engine.prepare_and_record_execution(
                organization_id=org.id,
                skill_id=skill.id,
                agent_id=awa.id,
                arguments={"path": "../../etc/passwd"},
                simulate=True,
            )

        # Shell injection blocked
        with pytest.raises(SkillExecutionSecurityError):
            await engine.prepare_and_record_execution(
                organization_id=org.id,
                skill_id=skill.id,
                agent_id=awa.id,
                arguments={"cmd": "ok; cat /etc/shadow"},
                simulate=True,
            )

        # Excessive permission blocked
        with pytest.raises(SkillExecutionSecurityError):
            await engine.prepare_and_record_execution(
                organization_id=org.id,
                skill_id=skill.id,
                agent_id=awa.id,
                requested_permissions=["shell_exec"],
                simulate=True,
            )

        # Valid simulated execution creates traceability record
        trace = await engine.prepare_and_record_execution(
            organization_id=org.id,
            skill_id=skill.id,
            agent_id=awa.id,
            arguments={"target": "report.md"},
            simulate=True,
        )
        assert trace.status == "executed_simulated"
        assert trace.sha256_hash == real_digest
        assert trace.skill_version == "1.2.0"
        assert trace.granted_permissions == ["read_file"]
        await session.commit()


@pytest.mark.asyncio
async def test_resource_locks_and_crash_recovery(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        ceo = (
            await session.execute(
                select(User).where(User.email == configured_test_env["CEO_EMAIL"])
            )
        ).scalar_one()
        awa = (
            await session.execute(
                select(Agent).where(Agent.organization_id == org.id, Agent.slug == "awa")
            )
        ).scalar_one()
        moussa = (
            await session.execute(
                select(Agent).where(Agent.organization_id == org.id, Agent.slug == "moussa")
            )
        ).scalar_one()
        mission = Mission(
            organization_id=org.id,
            department_id=awa.department_id,
            assigned_agent_id=awa.id,
            created_by_user_id=ceo.id,
            title="Mission Recovery",
            objective="Test locks and recovery",
            original_ceo_request="Test",
            execution_readiness="executing",
        )
        session.add(mission)
        await session.flush()

        rec = RecoveryService(session=session)
        await rec.acquire_resource_lock(
            organization_id=org.id,
            mission_id=mission.id,
            resource_key="deliverable:spec.md",
            agent_id=awa.id,
        )
        with pytest.raises(HTTPException) as exc_info:
            await rec.acquire_resource_lock(
                organization_id=org.id,
                mission_id=mission.id,
                resource_key="deliverable:spec.md",
                agent_id=moussa.id,
            )
        assert exc_info.value.status_code == 409

        assert (
            await rec.release_resource_lock(
                organization_id=org.id,
                resource_key="deliverable:spec.md",
                agent_id=awa.id,
            )
            is True
        )

        # Simulate stale RUNNING runtime session after crash
        stale = RuntimeSession(
            organization_id=org.id,
            mission_id=mission.id,
            runtime_name="fake_agent_runtime",
            adapter_kind="fake",
            is_simulated=True,
            agent_slug="awa",
            workspace_path="/tmp/ws",
            status="running",
            lifecycle_state="RUNNING",
        )
        session.add(stale)
        await session.flush()

        report = await rec.reconcile_after_restart(organization_id=org.id)
        assert str(stale.id) in report["recovered_session_ids"]
        assert str(mission.id) in report["missions_needing_intervention"]
        await session.refresh(stale)
        await session.refresh(mission)
        assert stale.lifecycle_state == "FAILED"
        assert mission.execution_readiness == "requires_intervention"
        await session.commit()
