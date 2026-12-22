"""Tests for real persistent CEO <-> Agent messaging from the Virtual Office."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from phase5_utils import ceo_headers, create_user_headers
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models.agent import Agent
from app.database.models.organization import Organization
from app.database.session import get_session_factory


@pytest.mark.asyncio
async def test_virtual_office_direct_messaging_persists_without_llm(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    headers = await ceo_headers(api_client, configured_test_env)
    settings = get_settings()
    assert settings.ANTIGRAVITY_PLANNING_ENABLED is False
    assert settings.ANTIGRAVITY_RUNTIME_ENABLED is False

    factory = get_session_factory()
    async with factory() as session:
        org = (
            await session.execute(select(Organization).where(Organization.slug == "nexora"))
        ).scalar_one()
        agents = {
            a.slug: a
            for a in (
                await session.execute(select(Agent).where(Agent.organization_id == org.id))
            )
            .scalars()
            .all()
        }

    awa_id = str(agents["awa"].id)
    moussa_id = str(agents["moussa"].id)
    spec_id = str(agents["software-analyst"].id)

    # Empty thread initially
    empty_resp = await api_client.get(
        f"/api/v1/virtual-office/agents/{moussa_id}/messages", headers=headers
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["messages"] == []
    assert empty_resp.json()["mode"] == "discussion_locked"

    # Send message to Moussa (enabled lead, non-executable)
    send_moussa = await api_client.post(
        f"/api/v1/virtual-office/agents/{moussa_id}/messages",
        headers=headers,
        json={"content": "Bonjour Moussa, quel est le plan technique ?"},
    )
    assert send_moussa.status_code == 200, send_moussa.text
    moussa_data = send_moussa.json()
    assert moussa_data["conversation_id"] is not None
    assert moussa_data["llm_enabled"] is False
    assert len(moussa_data["messages"]) == 2
    assert moussa_data["messages"][0]["sender_type"] == "ceo"
    assert moussa_data["messages"][1]["sender_type"] == "agent"
    assert moussa_data["messages"][1]["structured_payload"]["llm_invoked"] is False

    # Reload confirms PostgreSQL persistence
    reload_resp = await api_client.get(
        f"/api/v1/virtual-office/agents/{moussa_id}/messages", headers=headers
    )
    assert reload_resp.status_code == 200
    assert len(reload_resp.json()["messages"]) == 2

    # Send message to Awa -> returns real live project/decision counts
    send_awa = await api_client.post(
        f"/api/v1/virtual-office/agents/{awa_id}/messages",
        headers=headers,
        json={"content": "Fais-moi un point du jour."},
    )
    assert send_awa.status_code == 200
    assert "projet(s) actif(s)" in send_awa.json()["messages"][1]["content"]

    # Send message to Phase 2 disabled specialist -> recorded honestly in standby
    send_spec = await api_client.post(
        f"/api/v1/virtual-office/agents/{spec_id}/messages",
        headers=headers,
        json={"content": "Prépare les specs dès activation."},
    )
    assert send_spec.status_code == 200
    assert send_spec.json()["mode"] == "standby_phase2"
    assert "veille" in send_spec.json()["messages"][1]["content"].lower()

    # Org-less viewer cannot write messages
    _, viewer_headers = await create_user_headers(role="viewer")
    forbidden_resp = await api_client.post(
        f"/api/v1/virtual-office/agents/{moussa_id}/messages",
        headers=viewer_headers,
        json={"content": "Tentative non autorisée"},
    )
    assert forbidden_resp.status_code == 403


@pytest.mark.asyncio
async def test_virtual_office_ollama_local_discussion_and_fallback(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    headers = await ceo_headers(api_client, configured_test_env)
    settings = get_settings()
    monkeypatch.setattr(settings, "OLLAMA_PLANNING_ENABLED", True)
    monkeypatch.setattr(settings, "OLLAMA_DEFAULT_MODEL", "qwen2.5:3b")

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
    awa_id = str(awa.id)

    captured_payloads: list[dict[str, object]] = []

    class _FakeOllamaResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {
                "message": {
                    "role": "assistant",
                    "content": (
                        "Pour cadrer votre application : 1) Web ou mobile ? "
                        "2) Quel public ? 3) Quelles fonctions prioritaires ? "
                        "Moussa (Development) prendra le relais."
                    ),
                },
                "prompt_eval_count": 120,
                "eval_count": 48,
            }

    class _FakeAsyncClient:
        def __init__(self, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def post(self, url: str, json: dict[str, object]) -> _FakeOllamaResponse:
            assert url.endswith("/api/chat")
            captured_payloads.append(json)
            return _FakeOllamaResponse()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)

    ok_resp = await api_client.post(
        f"/api/v1/virtual-office/agents/{awa_id}/messages",
        headers=headers,
        json={"content": "J ai besoin d un application"},
    )
    assert ok_resp.status_code == 200, ok_resp.text
    data = ok_resp.json()
    assert data["mode"] == "ollama_discussion"
    assert data["ollama_enabled"] is True
    assert data["ollama_model"] == "qwen2.5:3b"
    assert data["llm_enabled"] is False
    last_msg = data["messages"][-1]
    assert "Moussa" in last_msg["content"]
    assert last_msg["structured_payload"]["provider"] == "ollama"
    assert last_msg["structured_payload"]["cost_usd"] == 0.0
    assert last_msg["structured_payload"]["total_tokens"] == 168
    assert captured_payloads and captured_payloads[0]["model"] == "qwen2.5:3b"

    # Error fallback keeps CEO message saved without 500
    class _BrokenAsyncClient(_FakeAsyncClient):
        async def post(self, url: str, json: dict[str, object]) -> _FakeOllamaResponse:
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(httpx, "AsyncClient", _BrokenAsyncClient)
    err_resp = await api_client.post(
        f"/api/v1/virtual-office/agents/{awa_id}/messages",
        headers=headers,
        json={"content": "Deuxième message"},
    )
    assert err_resp.status_code == 200
    err_last = err_resp.json()["messages"][-1]
    assert err_last["structured_payload"]["mode"] == "ollama_error"
    assert err_last["structured_payload"]["llm_invoked"] is False
