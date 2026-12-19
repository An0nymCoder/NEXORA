from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from phase5_utils import (
    ceo_headers,
    create_mission,
    create_owned_organization,
    create_user_headers,
)
from sqlalchemy import select

from app.database.models.audit_log import AuditLog
from app.database.models.event import EventRecord
from app.database.session import get_session_factory


@pytest.mark.asyncio
async def test_messages_validation_idempotency_access_and_org_isolation(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(api_client, headers, title="Mission communication")

    key = f"msg-{uuid.uuid4().hex}"
    payload = {
        "mission_id": mission["id"],
        "sender_agent_slug": "awa",
        "recipient_agent_slug": "moussa",
        "message_type": "INFORMATION_REQUEST",
        "content": "Merci de préparer la structure technique (information seulement).",
        "structured_payload": {"subject": "Préparation API", "priority": "normal"},
        "idempotency_key": key,
    }
    sent = await api_client.post("/api/v1/messages", headers=headers, json=payload)
    assert sent.status_code == 201, sent.text
    msg = sent.json()
    assert msg["sender_agent_slug"] == "awa"
    assert msg["recipient_agent_slug"] == "moussa"
    assert msg["thread_key"] == "direct:awa:moussa"
    assert msg["status"] == "SENT"

    # Idempotent replay returns the exact same message without duplicating the event.
    replay = await api_client.post("/api/v1/messages", headers=headers, json=payload)
    assert replay.status_code == 201
    assert replay.json()["id"] == msg["id"]
    listed_thread = await api_client.get(
        "/api/v1/messages",
        headers=headers,
        params={"thread_key": "direct:awa:moussa"},
    )
    assert listed_thread.status_code == 200
    assert listed_thread.json()["total"] == 1

    # Forbidden privilege/execution keys are rejected server-side (400).
    for bad_payload in (
        {"permissions": ["mission:transition"]},
        {"nested": {"execute": True}},
        {"role": "ceo"},
        {"ceo_approval": True},
    ):
        bad = await api_client.post(
            "/api/v1/messages",
            headers=headers,
            json={
                "mission_id": mission["id"],
                "sender_agent_slug": "awa",
                "recipient_agent_slug": "moussa",
                "message_type": "TASK_NOTIFICATION",
                "content": "Tentative interdite.",
                "structured_payload": bad_payload,
            },
        )
        assert bad.status_code == 400, bad.text
        assert "permission" in bad.json()["detail"].lower() or "interdit" in bad.json()["detail"]

    # Invalid message type is refused by schema validation.
    invalid_type = await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "message_type": "EXECUTE_MISSION",
            "content": "Type inconnu.",
        },
    )
    assert invalid_type.status_code == 422

    # A member without organization ownership is denied access to the CEO organization.
    member_id, member_headers = await create_user_headers("member")
    denied_member_send = await api_client.post(
        "/api/v1/messages",
        headers=member_headers,
        json={
            "mission_id": mission["id"],
            "message_type": "PROGRESS_REPORT",
            "content": "Tentative hors organisation.",
        },
    )
    assert denied_member_send.status_code == 403

    # In their own organization, a member can send messages but still cannot impersonate
    # an agent (non-CEO users never write on behalf of an agent).
    owned = await create_owned_organization(member_id)
    member_message = await api_client.post(
        "/api/v1/messages",
        headers=member_headers,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "PROGRESS_REPORT",
            "content": "Message propre du membre dans son organisation.",
            "recipient_user_id": str(member_id),
        },
    )
    assert member_message.status_code == 201, member_message.text
    assert member_message.json()["sender_agent_slug"] is None
    assert member_message.json()["structured_payload"] == {}

    impersonation = await api_client.post(
        "/api/v1/messages",
        headers=member_headers,
        json={
            "mission_id": owned["mission_id"],
            "sender_agent_slug": owned["agent_slug"],
            "message_type": "SYSTEM_NOTIFICATION",
            "content": "Tentative d'usurpation d'agent.",
        },
    )
    assert impersonation.status_code == 403
    assert "agent" in impersonation.json()["detail"].lower()

    # A member cannot address another human user directly.
    forbidden_recipient = await api_client.post(
        "/api/v1/messages",
        headers=member_headers,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "PROGRESS_REPORT",
            "content": "Destinataire interdit.",
            "recipient_user_id": str(uuid.uuid4()),
        },
    )
    assert forbidden_recipient.status_code == 403

    # CEO can address a member directly; read marking is idempotent and access controlled.
    to_member = await api_client.post(
        "/api/v1/messages",
        headers=headers,
        json={
            "mission_id": owned["mission_id"],
            "message_type": "SYSTEM_NOTIFICATION",
            "content": "Message du CEO au membre.",
            "recipient_user_id": str(member_id),
        },
    )
    assert to_member.status_code == 201
    to_member_id = to_member.json()["id"]

    _other_id, other_headers = await create_user_headers("member")
    denied_read = await api_client.post(
        f"/api/v1/messages/{to_member_id}/read", headers=other_headers
    )
    assert denied_read.status_code == 403
    marked = await api_client.post(f"/api/v1/messages/{to_member_id}/read", headers=member_headers)
    assert marked.status_code == 200
    assert marked.json()["marked_read"] is True
    assert marked.json()["message"]["status"] == "READ"
    marked_again = await api_client.post(
        f"/api/v1/messages/{to_member_id}/read", headers=member_headers
    )
    assert marked_again.status_code == 200
    assert marked_again.json()["marked_read"] is False

    # The member only sees their own organization's messages, never the main organization's.
    member_list = await api_client.get("/api/v1/messages", headers=member_headers)
    assert member_list.status_code == 200
    member_ids = {m["id"] for m in member_list.json()["items"]}
    assert msg["id"] not in member_ids
    assert to_member_id in member_ids
    assert all(
        m["organization_id"] == owned["organization_id"]
        for m in member_list.json()["items"]
    )

    conversations = await api_client.get("/api/v1/messages/conversations", headers=headers)
    assert conversations.status_code == 200
    assert conversations.json()["total"] >= 1
    assert any(c["thread_key"] == "direct:awa:moussa" for c in conversations.json()["items"])

    # Member cannot read another organization's orchestration resource even with permission.
    orch_resp = await api_client.post(
        "/api/v1/orchestrations",
        headers=headers,
        json={"mission_id": (await create_mission(api_client, headers))["id"]},
    )
    assert orch_resp.status_code == 200
    member_orch = await api_client.get(
        f"/api/v1/orchestrations/{orch_resp.json()['id']}", headers=member_headers
    )
    assert member_orch.status_code == 403


@pytest.mark.asyncio
async def test_collaboration_governance_accept_reject_audit_and_isolation(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    mission = await create_mission(api_client, headers, title="Mission collaboration")

    key = f"collab-{uuid.uuid4().hex}"
    collab_payload = {
        "mission_id": mission["id"],
        "requester_agent_slug": "awa",
        "target_agent_slug": "moussa",
        "scope": "Préparer le cadrage technique de la mission.",
        "idempotency_key": key,
    }
    created = await api_client.post(
        "/api/v1/collaborations", headers=headers, json=collab_payload
    )
    assert created.status_code == 201, created.text
    collab = created.json()
    assert collab["status"] == "PENDING"
    assert collab["requires_ceo_approval"] is True
    assert collab["approval_status"] == "PENDING"
    assert collab["request_message_id"] is not None
    assert collab["governance_request_id"] is not None
    governance_id = collab["governance_request_id"]

    # Idempotent replay returns the same request.
    replay = await api_client.post("/api/v1/collaborations", headers=headers, json=collab_payload)
    assert replay.status_code == 201
    assert replay.json()["id"] == collab["id"]

    # Specialist agents and self-collaboration are forbidden.
    specialist = await api_client.post(
        "/api/v1/collaborations",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "requester_agent_slug": "awa",
            "target_agent_slug": "software-developer",
            "scope": "Tentative avec spécialiste.",
        },
    )
    assert specialist.status_code == 403
    self_request = await api_client.post(
        "/api/v1/collaborations",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "requester_agent_slug": "awa",
            "target_agent_slug": "awa",
            "scope": "Auto-collaboration.",
        },
    )
    assert self_request.status_code == 400

    # Members have collaboration:request but cannot impersonate agents in Phase 5.
    _member_id, member_headers = await create_user_headers("member")
    member_create = await api_client.post(
        "/api/v1/collaborations",
        headers=member_headers,
        json={
            "mission_id": mission["id"],
            "requester_agent_slug": "awa",
            "target_agent_slug": "moussa",
            "scope": "Tentative membre.",
        },
    )
    assert member_create.status_code == 403
    member_get = await api_client.get(
        f"/api/v1/collaborations/{collab['id']}", headers=member_headers
    )
    assert member_get.status_code == 403
    member_list = await api_client.get("/api/v1/collaborations", headers=member_headers)
    assert member_list.status_code == 200
    assert member_list.json()["total"] == 0

    # Acceptance before CEO approval is refused (409).
    too_early = await api_client.post(
        f"/api/v1/collaborations/{collab['id']}/respond",
        headers=headers,
        json={"decision": "accept", "reason": "Acceptation prématurée."},
    )
    assert too_early.status_code == 409
    assert "validation CEO" in too_early.json()["detail"]

    # Governance list/counts and role enforcement.
    gov_list = await api_client.get(
        "/api/v1/governance/requests", headers=headers, params={"status": "PENDING"}
    )
    assert gov_list.status_code == 200
    gov_items = {item["id"]: item for item in gov_list.json()["items"]}
    assert governance_id in gov_items
    assert gov_items[governance_id]["request_type"] == "COLLABORATION_APPROVAL"
    assert gov_list.json()["counts_by_status"]["PENDING"] >= 1

    non_ceo_decision = await api_client.post(
        f"/api/v1/governance/requests/{governance_id}/decision",
        headers=member_headers,
        json={"decision": "approve", "reason": "Auto-approbation interdite."},
    )
    assert non_ceo_decision.status_code == 403

    approved = await api_client.post(
        f"/api/v1/governance/requests/{governance_id}/decision",
        headers=headers,
        json={"decision": "approve", "reason": "Collaboration validée par le CEO."},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["request"]["status"] == "APPROVED"
    assert approved.json()["collaboration_status"] == "PENDING"

    # Duplicate decision on an already decided request is a conflict.
    again = await api_client.post(
        f"/api/v1/governance/requests/{governance_id}/decision",
        headers=headers,
        json={"decision": "reject", "reason": "Double décision."},
    )
    assert again.status_code == 409

    accepted = await api_client.post(
        f"/api/v1/collaborations/{collab['id']}/respond",
        headers=headers,
        json={"decision": "accept", "reason": "Collaboration acceptée après validation."},
    )
    assert accepted.status_code == 200, accepted.text
    accepted_body = accepted.json()
    assert accepted_body["status"] == "ACCEPTED"
    assert accepted_body["approval_status"] == "APPROVED"
    assert accepted_body["response_message_id"] is not None

    second_response = await api_client.post(
        f"/api/v1/collaborations/{collab['id']}/respond",
        headers=headers,
        json={"decision": "reject", "reason": "Déjà traitée."},
    )
    assert second_response.status_code == 409

    # Rejection through governance closes the collaboration immediately.
    reject_collab = await api_client.post(
        "/api/v1/collaborations",
        headers=headers,
        json={
            "mission_id": mission["id"],
            "requester_agent_slug": "aminata",
            "target_agent_slug": "cheikh",
            "scope": "Collaboration à refuser.",
        },
    )
    assert reject_collab.status_code == 201
    reject_id = reject_collab.json()["id"]
    reject_gov_id = reject_collab.json()["governance_request_id"]
    rejected = await api_client.post(
        f"/api/v1/governance/requests/{reject_gov_id}/decision",
        headers=headers,
        json={"decision": "reject", "reason": "Refusée par le CEO."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["request"]["status"] == "REJECTED"
    assert rejected.json()["collaboration_status"] == "REJECTED"
    rejected_collab = await api_client.get(
        f"/api/v1/collaborations/{reject_id}", headers=headers
    )
    assert rejected_collab.status_code == 200
    assert rejected_collab.json()["status"] == "REJECTED"
    assert rejected_collab.json()["approval_status"] == "REJECTED"
    respond_rejected = await api_client.post(
        f"/api/v1/collaborations/{reject_id}/respond",
        headers=headers,
        json={"decision": "accept", "reason": "Tentative après refus."},
    )
    assert respond_rejected.status_code == 409

    # Persisted events and audit trail.
    factory = get_session_factory()
    async with factory() as session:
        event_types = {
            row[0] for row in (await session.execute(select(EventRecord.type))).fetchall()
        }
        actions = {
            row[0] for row in (await session.execute(select(AuditLog.action))).fetchall()
        }
    expected_events = {
        "agent.message.created",
        "collaboration.requested",
        "collaboration.accepted",
        "collaboration.rejected",
        "governance.approval_required",
        "governance.approved",
        "governance.rejected",
    }
    assert expected_events.issubset(event_types)
    expected_actions = {
        "collaboration.requested",
        "collaboration.accepted",
        "governance.approved",
        "governance.rejected",
    }
    assert expected_actions.issubset(actions)
