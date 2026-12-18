from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_organization_overview_exposes_5_leads_and_18_disabled_specialists(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    login_resp = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": configured_test_env["CEO_EMAIL"],
            "password": configured_test_env["CEO_INITIAL_PASSWORD"],
        },
    )
    token = login_resp.json()["access_token"]

    overview_resp = await api_client.get(
        "/api/v1/organization/overview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert overview_resp.status_code == 200
    data = overview_resp.json()

    assert data["organization"]["slug"] == "nexora"
    assert len(data["departments"]) == 5

    leads = data["phase_1_leads"]
    assert len(leads) == 5
    assert {lead["slug"] for lead in leads} == {
        "awa",
        "moussa",
        "fatou",
        "aminata",
        "cheikh",
    }
    for lead in leads:
        assert lead["is_enabled"] is True
        assert lead["is_executable"] is False
        assert lead["status"] == "configured"

    assert data["phase_2_specialists_count"] == 18
    assert data["phase_2_enabled_count"] == 0
    assert data["active_missions_count"] is None
    assert data["pending_approvals_count"] is None
