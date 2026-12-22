from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

from app.database.session import get_session_factory

API_ROOT = Path(__file__).resolve().parents[1]


async def test_migrations_create_expected_tables_and_roundtrip(
    api_client,
    configured_test_env: dict[str, str],
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            text(
                """
                SELECT tablename
                FROM pg_tables
                WHERE schemaname = 'public'
                ORDER BY tablename
                """
            )
        )
        tables = {row[0] for row in result.fetchall()}

    expected = {
        "users",
        "organization",
        "departments",
        "agents",
        "audit_logs",
        "roles",
        "permissions",
        "role_permissions",
        "user_roles",
        "events",
        "conversations",
        "conversation_messages",
        "missions",
        "mission_dependencies",
        "mission_logs",
        "runtime_sessions",
        "skills",
        "skill_import_logs",
        "skill_review_history",
        "mission_skill_selections",
        "awa_plan_drafts",
        "ai_budget_accounts",
        "ai_budget_reservations",
        "agent_activity_events",
        "agent_messages",
        "agent_skills",
        "collaboration_requests",
        "event_outbox",
        "governance_requests",
        "mission_deliverables",
        "orchestration_tasks",
        "orchestrations",
        "resource_locks",
        "skill_executions",
        "task_assignments",
        "workflow_definitions",
        "workflow_instances",
        "workflow_steps",
        "workflow_transitions",
        "alembic_version",
    }
    assert expected.issubset(tables)

    alembic_bin = Path(sys.executable).parent / "alembic"
    down = subprocess.run(
        [str(alembic_bin), "downgrade", "base"],
        cwd=str(API_ROOT),
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert down.returncode == 0, down.stderr

    up = subprocess.run(
        [str(alembic_bin), "upgrade", "head"],
        cwd=str(API_ROOT),
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    assert up.returncode == 0, up.stderr
