"""Phase 9 stabilization tests: sandbox profile, Outbox worker, 18 specialists, governance."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.agent import Agent
from app.database.models.event import EventOutbox
from app.database.models.organization import Organization
from app.database.session import get_session_factory
from app.modules.events.event_manager import persist_event
from app.modules.events.outbox import OutboxConsumerDeduplicator, OutboxService
from app.modules.runtime.lifecycle import ResourceLimits, apply_posix_resource_limits
from app.modules.runtime.sandbox_profile import (
    build_docker_sandbox_args,
    build_sandbox_profile,
    probe_host_sandbox_capabilities,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def test_phase9_1_sandbox_profile_seccomp_and_posix_limits(tmp_path: Path) -> None:
    limits = ResourceLimits(max_duration_seconds=30, max_memory_mb=256, max_processes=6)
    profile = build_sandbox_profile(limits)
    assert profile.cgroups_v2_memory_max_bytes == 256 * 1024 * 1024
    assert profile.cgroups_v2_pids_max == 6
    assert profile.network_mode == "none"
    assert profile.read_only_root is True

    work_dir = tmp_path / "work"
    work_dir.mkdir()
    args = build_docker_sandbox_args(profile=profile, workspace_work_dir=work_dir)
    assert "--network=none" in args
    assert "--cap-drop=ALL" in args
    assert "--read-only" in args
    assert "--security-opt=no-new-privileges:true" in args

    seccomp_path = REPO_ROOT / profile.seccomp_profile_path
    assert seccomp_path.exists()
    seccomp = json.loads(seccomp_path.read_text(encoding="utf-8"))
    blocked_syscalls = set(seccomp["syscalls"][0]["names"])
    assert {"ptrace", "mount", "unshare", "bpf", "kexec_load"}.issubset(blocked_syscalls)

    # Probe is read-only and does not raise
    caps = probe_host_sandbox_capabilities()
    assert "cgroup_v2_available" in caps
    assert callable(apply_posix_resource_limits)


@pytest.mark.asyncio
async def test_phase9_2_outbox_stuck_detection_dedup_and_worker_loop(
    api_client: AsyncClient,
) -> None:
    from workers.outbox_worker import get_worker_health, run_worker_loop

    factory = get_session_factory()
    now = datetime.now(UTC)
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        await persist_event(
            session,
            event_type="system.health_changed",
            aggregate_type="organization",
            aggregate_id=str(org.id),
            organization_id=org.id,
            payload={"phase": 9, "check": "stuck"},
        )
        outbox = (
            await session.execute(
                select(EventOutbox).order_by(EventOutbox.sequence_id.desc()).limit(1)
            )
        ).scalar_one()
        # Simulate an old pending entry stuck for 10 minutes
        outbox.created_at = now - timedelta(minutes=10)
        await session.flush()

        stuck = await OutboxService.detect_stuck_entries(
            session, organization_ids=[org.id], stale_after_seconds=300, now=now
        )
        assert any(item.id == outbox.id for item in stuck)

        dedup = OutboxConsumerDeduplicator(max_entries=128)
        assert not dedup.seen_or_record(
            event_id=outbox.event_id, sequence_id=outbox.sequence_id
        )
        assert dedup.seen_or_record(
            event_id=outbox.event_id, sequence_id=outbox.sequence_id
        )
        await session.rollback()

    # Run continuous worker loop for 2 controlled iterations
    stop_event = asyncio.Event()
    await run_worker_loop(stop_event=stop_event, max_iterations=2)
    health = get_worker_health()
    assert health["running"] is False
    assert int(health["iterations"]) >= 2
    assert health["last_tick_at"] is not None


@pytest.mark.asyncio
async def test_phase9_4_eighteen_specialist_yamls_and_db_consistency(
    api_client: AsyncClient,
) -> None:
    roster = json.loads((REPO_ROOT / "agents" / "roster.json").read_text(encoding="utf-8"))
    specs = roster["phase_2_planned_specialists"]
    assert len(specs) == 18

    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        db_agents = {
            a.slug: a
            for a in (
                await session.execute(select(Agent).where(Agent.organization_id == org.id))
            )
            .scalars()
            .all()
        }

        for sp in specs:
            slug = sp["id"]
            dept = sp["department"]
            yaml_path = REPO_ROOT / "agents" / dept / f"{slug}.yaml"
            assert yaml_path.exists(), f"Missing specialist YAML: {yaml_path}"
            parsed = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            assert parsed["id"] == slug
            assert parsed["department"] == dept
            assert parsed["reports_to"] == sp["reports_to"]
            assert parsed["phase"] == 2
            assert parsed["enabled"] is False
            assert parsed["executable"] is False
            assert parsed["mission"]
            assert len(parsed["competencies"]) >= 2
            assert len(parsed["exclusions"]) >= 2
            assert parsed["validation_tests"]["functional"]
            assert parsed["validation_tests"]["security"]

            db_ag = db_agents[slug]
            assert db_ag.is_enabled is False
            assert db_ag.is_executable is False


def test_phase9_7_global_execution_locks_preserved() -> None:
    settings = get_settings()
    assert settings.ANTIGRAVITY_PLANNING_ENABLED is False
    assert settings.ANTIGRAVITY_RUNTIME_ENABLED is False
    assert settings.SKILLS_ALLOW_SCRIPT_EXECUTION is False
