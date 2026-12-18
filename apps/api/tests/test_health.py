from __future__ import annotations

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.asyncio
async def test_health_endpoint_reports_postgres_and_redis_up(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "NEXORA"
    assert data["dependencies"]["postgresql"]["status"] == "up"
    assert data["dependencies"]["redis"]["status"] == "up"


def test_settings_reject_short_or_placeholder_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:5442/db")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6380/0")
    monkeypatch.setenv("JWT_SECRET_KEY", "short")
    monkeypatch.setenv("CEO_EMAIL", "ceo@nexora.dev")
    monkeypatch.setenv("CEO_INITIAL_PASSWORD", "StrongPassword123!")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
