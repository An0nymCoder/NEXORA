from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.database.models.audit_log import AuditLog
from app.database.session import get_session_factory
from app.repositories.user_repository import UserRepository


@pytest.mark.asyncio
async def test_private_routes_reject_unauthenticated_requests(api_client: AsyncClient) -> None:
    me_resp = await api_client.get("/api/v1/auth/me")
    assert me_resp.status_code == 401

    org_resp = await api_client.get("/api/v1/organization/overview")
    assert org_resp.status_code == 401

    bad_resp = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    )
    assert bad_resp.status_code == 401


@pytest.mark.asyncio
async def test_ceo_login_success_and_invalid_password(
    api_client: AsyncClient,
    configured_test_env: dict[str, str],
) -> None:
    # Invalid password must fail with 401
    bad_login = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": configured_test_env["CEO_EMAIL"],
            "password": "WrongPassword123!",
        },
    )
    assert bad_login.status_code == 401

    # Valid CEO credentials succeed
    ok_login = await api_client.post(
        "/api/v1/auth/login",
        json={
            "email": configured_test_env["CEO_EMAIL"],
            "password": configured_test_env["CEO_INITIAL_PASSWORD"],
        },
    )
    assert ok_login.status_code == 200
    body = ok_login.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == configured_test_env["CEO_EMAIL"]
    assert body["user"]["role"] == "ceo"
    assert "password" not in body["user"]
    assert "password_hash" not in body["user"]

    # Access protected /auth/me endpoint
    token = body["access_token"]
    me_resp = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["user"]["email"] == configured_test_env["CEO_EMAIL"]

    # Logout revokes JWT in Redis
    logout_resp = await api_client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json()["status"] == "logged_out"

    # Reusing revoked token must fail with 401
    revoked_me = await api_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert revoked_me.status_code == 401


@pytest.mark.asyncio
async def test_user_creation_uses_argon2_and_writes_audit_log(
    api_client: AsyncClient,
) -> None:
    factory = get_session_factory()
    async with factory() as session:
        repo = UserRepository(session)
        existing = await repo.get_by_email("collaborator@nexora.dev")
        if existing is None:
            pw = "Collab-Test-Password-2026!"
            user = await repo.create(
                email="collaborator@nexora.dev",
                full_name="Test Collaborator",
                password_hash=hash_password(pw),
                role="member",
            )
            await session.commit()
            assert user.password_hash.startswith("$argon2")
            assert verify_password(pw, user.password_hash) is True
            assert verify_password("wrong", user.password_hash) is False

        audit_rows = await session.execute(
            select(AuditLog).where(AuditLog.action == "bootstrap.ceo.created")
        )
        assert audit_rows.scalar_one_or_none() is not None
    assert get_settings().APP_ENV == "test"
