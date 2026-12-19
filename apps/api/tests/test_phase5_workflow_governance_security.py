from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from phase5_utils import (
    ceo_headers,
    complete_mission,
    create_mission,
    create_parallel_orchestration_fixture,
    create_user_headers,
    initialize_orchestration,
)
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.audit_log import AuditLog
from app.database.models.event import EventRecord
from app.database.session import close_db_engine, get_session_factory, init_db_engine
from app.main import create_app
from app.modules.phase5.constants import EXECUTION_TASK_STATUSES
from app.modules.phase5.workflow_machine import (
    validate_preparation_transition,
    validate_ready_conditions,
)


def test_workflow_machine_rejects_execution_states_and_premature_ready() -> None:
    for target in EXECUTION_TASK_STATUSES:
        ok, reason = validate_preparation_transition(
            current_status="READY", target_status=target
        )
        assert ok is False
        assert reason is not None and "Phase 5" in reason

    ok, _reason = validate_preparation_transition(
        current_status="BLOCKED", target_status="READY"
    )
    assert ok is True
    ready_ok, ready_reason = validate_ready_conditions(
        target_status="READY", unmet_dependency_ids=["dep-1"]
    )
    assert ready_ok is False
    assert ready_reason is not None and "prématuré" in ready_reason
    ready_ok2, _ = validate_ready_conditions(target_status="READY", unmet_dependency_ids=[])
    assert ready_ok2 is True
    invalid_ok, _ = validate_preparation_transition(
        current_status="READY", target_status="UNKNOWN"
    )
    assert invalid_ok is False


@pytest.mark.asyncio
async def test_workflow_steps_transitions_guards_idempotency_and_restart(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    fixture = await create_parallel_orchestration_fixture(api_client, headers)
    root = fixture["root"]
    child_a = fixture["child_a"]
    grandchild = fixture["grandchild"]
    orch = await initialize_orchestration(api_client, headers, root["id"])
    workflow_id = orch["workflow_instance_id"]
    assert workflow_id is not None

    detail_resp = await api_client.get(f"/api/v1/workflows/{workflow_id}", headers=headers)
    assert detail_resp.status_code == 200, detail_resp.text
    detail = detail_resp.json()
    assert detail["mission_id"] == root["id"]
    assert detail["step_count"] == 4
    assert detail["status"] == "BLOCKED"
    steps_by_mission = {s["mission_id"]: s for s in detail["steps"]}
    assert steps_by_mission[root["id"]]["wave"] == 1
    assert steps_by_mission[child_a["id"]]["wave"] == 2
    assert steps_by_mission[child_a["id"]]["is_parallel"] is True
    assert steps_by_mission[grandchild["id"]]["wave"] == 3
    assert len(detail["transitions"]) >= 4

    steps_resp = await api_client.get(
        f"/api/v1/workflows/{workflow_id}/steps", headers=headers
    )
    assert steps_resp.status_code == 200
    assert len(steps_resp.json()) == 4
    transitions_resp = await api_client.get(
        f"/api/v1/workflows/{workflow_id}/transitions", headers=headers
    )
    assert transitions_resp.status_code == 200
    assert len(transitions_resp.json()) >= 4

    listed = await api_client.get(
        "/api/v1/workflows", headers=headers, params={"mission_id": root["id"]}
    )
    assert listed.status_code == 200
    assert listed.json()["total"] >= 1
    assert any(item["id"] == workflow_id for item in listed.json()["items"])

    root_step_id = steps_by_mission[root["id"]]["id"]
    child_step_id = steps_by_mission[child_a["id"]]["id"]

    # Execution states can never be triggered by Phase 5.
    for target in ("IN_PROGRESS", "COMPLETED", "FAILED"):
        blocked = await api_client.post(
            f"/api/v1/workflows/{workflow_id}/steps/{root_step_id}/transition",
            headers=headers,
            json={"target_status": target, "reason": "Tentative d'exécution."},
        )
        assert blocked.status_code == 409
        assert "Phase 5" in blocked.json()["detail"]

    unknown_target = await api_client.post(
        f"/api/v1/workflows/{workflow_id}/steps/{root_step_id}/transition",
        headers=headers,
        json={"target_status": "BOGUS", "reason": "Statut inconnu."},
    )
    assert unknown_target.status_code == 409

    # Premature READY is refused while dependencies are not completed.
    premature = await api_client.post(
        f"/api/v1/workflows/{workflow_id}/steps/{child_step_id}/transition",
        headers=headers,
        json={"target_status": "READY", "reason": "Déblocage prématuré."},
    )
    assert premature.status_code == 409
    assert "prématuré" in premature.json()["detail"].lower()

    # Valid preparation transition with idempotency key.
    idem = f"transition-{uuid.uuid4().hex}"
    assigned = await api_client.post(
        f"/api/v1/workflows/{workflow_id}/steps/{root_step_id}/transition",
        headers=headers,
        json={
            "target_status": "ASSIGNED",
            "reason": "Mission marquée assignée en préparation.",
            "idempotency_key": idem,
        },
    )
    assert assigned.status_code == 200, assigned.text
    assigned_body = assigned.json()
    transition_id = assigned_body["transition"]["id"]
    assert assigned_body["transition"]["from_status"] == "READY"
    assert assigned_body["transition"]["to_status"] == "ASSIGNED"
    assert assigned_body["workflow"]["status"] == "BLOCKED"

    # Replaying the same idempotency key returns the same transition (no duplicate).
    replay = await api_client.post(
        f"/api/v1/workflows/{workflow_id}/steps/{root_step_id}/transition",
        headers=headers,
        json={
            "target_status": "ASSIGNED",
            "reason": "Rejeu idempotent.",
            "idempotency_key": idem,
        },
    )
    assert replay.status_code == 200
    assert replay.json()["transition"]["id"] == transition_id
    matching = [
        t for t in replay.json()["workflow"]["transitions"] if t["id"] == transition_id
    ]
    assert len(matching) == 1

    # Invalid preparation transition (ASSIGNED cannot jump to PENDING_ASSIGNMENT).
    invalid_transition = await api_client.post(
        f"/api/v1/workflows/{workflow_id}/steps/{root_step_id}/transition",
        headers=headers,
        json={"target_status": "PENDING_ASSIGNMENT", "reason": "Retour invalide."},
    )
    assert invalid_transition.status_code == 409

    back_to_ready = await api_client.post(
        f"/api/v1/workflows/{workflow_id}/steps/{root_step_id}/transition",
        headers=headers,
        json={
            "target_status": "READY",
            "reason": "Mission prête après vérification.",
            "idempotency_key": f"{idem}:ready",
        },
    )
    assert back_to_ready.status_code == 200, back_to_ready.text
    assert back_to_ready.json()["transition"]["from_status"] == "ASSIGNED"
    assert back_to_ready.json()["transition"]["to_status"] == "READY"

    # Orchestration remains consistent with manual workflow preparation status.
    orch_after = await api_client.get(
        f"/api/v1/orchestrations/{orch['id']}", headers=headers
    )
    assert orch_after.status_code == 200
    root_task = next(t for t in orch_after.json()["tasks"] if t["mission_id"] == root["id"])
    assert root_task["status"] == "READY"

    # Persisted workflow events.
    factory = get_session_factory()
    async with factory() as session:
        event_types = {
            row[0] for row in (await session.execute(select(EventRecord.type))).fetchall()
        }
        actions = {
            row[0] for row in (await session.execute(select(AuditLog.action))).fetchall()
        }
    assert {"workflow.created", "workflow.transitioned", "workflow.blocked"}.issubset(
        event_types
    )
    assert {"workflow.transition", "workflow.transition.denied"}.issubset(actions)

    # Restart resilience.
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh_client:
        restored = await fresh_client.get(
            f"/api/v1/workflows/{workflow_id}", headers=headers
        )
        assert restored.status_code == 200
        body = restored.json()
        restored_steps = {s["mission_id"]: s for s in body["steps"]}
        assert restored_steps[root["id"]]["status"] == "READY"
        restored_transitions = {t["id"]: t for t in body["transitions"]}
        assert transition_id in restored_transitions


@pytest.mark.asyncio
async def test_workflow_dependencies_governance_block_unblock_cancel_and_events(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    root = await create_mission(api_client, headers, title="Workflow root")
    child = await create_mission(
        api_client,
        headers,
        title="Workflow child",
        department_slug="audiovisual",
        assigned_agent_slug="fatou",
        parent_mission_id=uuid.UUID(root["id"]),
        depends_on_mission_ids=[uuid.UUID(root["id"])],
    )
    orch = await initialize_orchestration(api_client, headers, root["id"])
    workflow_id = orch["workflow_instance_id"]
    detail = (
        await api_client.get(f"/api/v1/workflows/{workflow_id}", headers=headers)
    ).json()
    steps_by_mission = {s["mission_id"]: s for s in detail["steps"]}
    assert steps_by_mission[root["id"]]["status"] == "READY"
    assert steps_by_mission[child["id"]]["status"] == "BLOCKED"
    assert detail["status"] == "BLOCKED"

    # Completing prerequisite unlocks child after deterministic recompute.
    await complete_mission(api_client, headers, root)
    recomputed = await api_client.post(
        f"/api/v1/orchestrations/{orch['id']}/recompute", headers=headers
    )
    assert recomputed.status_code == 200, recomputed.text
    wf_unlocked = (
        await api_client.get(f"/api/v1/workflows/{workflow_id}", headers=headers)
    ).json()
    assert {s["mission_id"]: s for s in wf_unlocked["steps"]}[child["id"]]["status"] == (
        "READY"
    )
    assert wf_unlocked["status"] == "READY"

    # CEO blocks the child mission -> task + workflow step become BLOCKED.
    blocked = await api_client.post(
        f"/api/v1/governance/missions/{child['id']}/block",
        headers=headers,
        json={"reason": "Blocage préparation par le CEO."},
    )
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["new_status"] == "blocked"
    wf_blocked = (
        await api_client.get(f"/api/v1/workflows/{workflow_id}", headers=headers)
    ).json()
    assert {s["mission_id"]: s for s in wf_blocked["steps"]}[child["id"]]["status"] == (
        "BLOCKED"
    )
    block_again = await api_client.post(
        f"/api/v1/governance/missions/{child['id']}/block",
        headers=headers,
        json={"reason": "Double blocage."},
    )
    assert block_again.status_code == 409

    # Unblock returns mission to queued preparation (never starts execution) and task READY.
    unblocked = await api_client.post(
        f"/api/v1/governance/missions/{child['id']}/unblock",
        headers=headers,
        json={"reason": "Déblocage préparation par le CEO."},
    )
    assert unblocked.status_code == 200, unblocked.text
    assert unblocked.json()["new_status"] == "queued"
    wf_ready = (
        await api_client.get(f"/api/v1/workflows/{workflow_id}", headers=headers)
    ).json()
    assert {s["mission_id"]: s for s in wf_ready["steps"]}[child["id"]]["status"] == (
        "READY"
    )

    # Cancellation propagates deterministically to task, workflow and events.
    cancelled = await api_client.post(
        f"/api/v1/governance/missions/{child['id']}/cancel",
        headers=headers,
        json={"reason": "Annulation définitive par le CEO."},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["new_status"] == "cancelled"
    wf_cancelled = (
        await api_client.get(f"/api/v1/workflows/{workflow_id}", headers=headers)
    ).json()
    assert {s["mission_id"]: s for s in wf_cancelled["steps"]}[child["id"]]["status"] == (
        "CANCELLED"
    )
    assert wf_cancelled["status"] == "CANCELLED"
    cancel_again = await api_client.post(
        f"/api/v1/governance/missions/{child['id']}/cancel",
        headers=headers,
        json={"reason": "Double annulation."},
    )
    assert cancel_again.status_code == 409

    factory = get_session_factory()
    async with factory() as session:
        event_types = {
            row[0] for row in (await session.execute(select(EventRecord.type))).fetchall()
        }
        actions = {
            row[0] for row in (await session.execute(select(AuditLog.action))).fetchall()
        }
        governance_count = len(
            (
                await session.execute(
                    select(AuditLog).where(
                        AuditLog.action.in_(
                            [
                                "governance.mission.block",
                                "governance.mission.unblock",
                                "governance.mission.cancel",
                            ]
                        )
                    )
                )
            ).all()
        )
    assert "mission.cancelled" in event_types
    assert {"governance.mission.block", "governance.mission.unblock"}.issubset(actions)
    assert governance_count >= 3

    # Restart resilience of cancelled workflow state.
    await close_db_engine()
    init_db_engine(get_settings())
    fresh_app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=fresh_app), base_url="http://testserver"
    ) as fresh_client:
        restored = await fresh_client.get(
            f"/api/v1/workflows/{workflow_id}", headers=headers
        )
        assert restored.status_code == 200
        assert restored.json()["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_phase5_security_boundary_and_ceo_supervision(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    settings = get_settings()
    assert settings.ANTIGRAVITY_RUNTIME_ENABLED is False
    assert settings.ANTIGRAVITY_PLANNING_ENABLED is False

    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(api_client, headers, title="Mission sécurité")
    orch = await initialize_orchestration(api_client, headers, mission["id"])
    assert orch["status"] == "READY"

    # No execution endpoint exists for Phase 5 resources.
    for path in (
        f"/api/v1/orchestrations/{orch['id']}/execute",
        f"/api/v1/workflows/{orch['workflow_instance_id']}/execute",
        f"/api/v1/missions/{mission['id']}/execute",
    ):
        resp = await api_client.post(path, headers=headers, json={})
        assert resp.status_code in {404, 405}

    # Specialists remain disabled and cannot receive messages.
    all_agents = await api_client.get("/api/v1/agents", headers=headers)
    assert all_agents.status_code == 200
    specialists = [a for a in all_agents.json() if a["phase"] == 2]
    assert len(specialists) == 18
    assert all(s["is_enabled"] is False and s["is_executable"] is False for s in specialists)

    specialist_message = await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "sender_agent_slug": "awa",
            "recipient_agent_slug": "software-developer",
            "message_type": "TASK_NOTIFICATION",
            "content": "Tentative vers spécialiste désactivé.",
        },
    )
    assert specialist_message.status_code == 403

    # Supervision returns real PostgreSQL facts and only the 5 active Phase 1 leads.
    overview = await api_client.get("/api/v1/supervision/overview", headers=headers)
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["enabled_leads"] == 5
    assert body["disabled_specialists"] == 18
    assert body["orchestrations_total"] >= 1
    assert body["active_assignments"] >= 1
    assert "READY" in body["counts_by_status_meta"]["orchestration_tasks"]
    assert body["missions_total"] >= 1
    assert body["recent_events"]
    assert body["organization_id"]

    supervised_agents = await api_client.get("/api/v1/supervision/agents", headers=headers)
    assert supervised_agents.status_code == 200
    agents_body = supervised_agents.json()
    assert {a["slug"] for a in agents_body["active_leads"]} == {
        "awa",
        "moussa",
        "fatou",
        "aminata",
        "cheikh",
    }
    assert agents_body["disabled_specialists_count"] == 18
    assert agents_body["disabled_specialists_enabled_count"] == 0
    assert all(a["phase"] == 1 and a["is_enabled"] for a in agents_body["active_leads"])

    # Members cannot access CEO supervision (organization isolation) nor mutate workflows.
    _member_id, member_headers = await create_user_headers("member")
    assert (
        await api_client.get("/api/v1/supervision/overview", headers=member_headers)
    ).status_code == 403
    wf_detail = await api_client.get(
        f"/api/v1/workflows/{orch['workflow_instance_id']}", headers=headers
    )
    assert wf_detail.status_code == 200
    wf_step_id = wf_detail.json()["steps"][0]["id"]
    member_transition = await api_client.post(
        f"/api/v1/workflows/{orch['workflow_instance_id']}/steps/{wf_step_id}/transition",
        headers=member_headers,
        json={"target_status": "BLOCKED", "reason": "Tentative membre."},
    )
    assert member_transition.status_code == 403

    # AI agent identities never hold human/governance permissions.
    _ai_id, ai_headers = await create_user_headers("ai_agent")
    for method, path in (
        ("get", "/api/v1/supervision/overview"),
        ("get", "/api/v1/governance/requests"),
        ("get", "/api/v1/orchestrations"),
    ):
        resp = await getattr(api_client, method)(path, headers=ai_headers)
        assert resp.status_code == 403
    ai_decision = await api_client.post(
        f"/api/v1/governance/requests/{uuid.uuid4()}/decision",
        headers=ai_headers,
        json={"decision": "approve", "reason": "Auto-approbation IA interdite."},
    )
    assert ai_decision.status_code == 403

    # Unknown governance decision is 404 for the CEO, but authorization is enforced first.
    missing_decision = await api_client.post(
        f"/api/v1/governance/requests/{uuid.uuid4()}/decision",
        headers=headers,
        json={"decision": "approve", "reason": "Test 404."},
    )
    assert missing_decision.status_code == 404
    missing_as_member = await api_client.post(
        f"/api/v1/governance/requests/{uuid.uuid4()}/decision",
        headers=member_headers,
        json={"decision": "approve", "reason": "Escalade de privilèges."},
    )
    assert missing_as_member.status_code == 403
