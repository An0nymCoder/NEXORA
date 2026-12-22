from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncGenerator
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import asyncpg
import pytest
import pytest_asyncio
import redis.asyncio as aioredis
from dotenv import dotenv_values
from httpx import ASGITransport, AsyncClient

REPO_ROOT = Path(__file__).resolve().parents[3]
API_ROOT = Path(__file__).resolve().parents[1]


def _load_base_env() -> dict[str, str]:
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        raw = dotenv_values(env_file)
        return {k: str(v) for k, v in raw.items() if v is not None}
    return {}


def _replace_db_name(db_url: str, new_db: str) -> str:
    parsed = urlparse(db_url)
    return urlunparse(parsed._replace(path=f"/{new_db}"))


def _replace_redis_db(redis_url: str, db_index: int) -> str:
    parsed = urlparse(redis_url)
    return urlunparse(parsed._replace(path=f"/{db_index}"))


@pytest.fixture(scope="session")
def test_env_urls() -> dict[str, str]:
    base_env = _load_base_env()
    base_db = os.environ.get("DATABASE_URL") or base_env.get("DATABASE_URL")
    base_redis = os.environ.get("REDIS_URL") or base_env.get("REDIS_URL")
    if not base_db or not base_redis:
        raise RuntimeError("DATABASE_URL and REDIS_URL must be configured for integration tests.")

    test_db_url = _replace_db_name(base_db, "nexora_test")
    parsed_test = urlparse(test_db_url)
    if parsed_test.hostname not in {"127.0.0.1", "localhost", None} or parsed_test.port == 5443:
        raise RuntimeError(
            f"Refusing to run destructive test suite against non-local/staging DB: "
            f"{parsed_test.hostname}:{parsed_test.port}"
        )
    admin_db_url = _replace_db_name(base_db, "postgres").replace(
        "postgresql+asyncpg://", "postgresql://"
    )
    test_redis_url = _replace_redis_db(base_redis, 15)

    return {
        "DATABASE_URL": test_db_url,
        "ADMIN_DATABASE_URL": admin_db_url,
        "REDIS_URL": test_redis_url,
        "CEO_EMAIL": "test-ceo@nexora.dev",
        "CEO_INITIAL_PASSWORD": "Test-Strong-CEO-Password-2026!",
        "JWT_SECRET_KEY": "test-jwt-secret-key-at-least-32-chars-long-ok",
    }


@pytest.fixture(scope="session")
def configured_test_env(test_env_urls: dict[str, str]) -> dict[str, str]:
    """Configure environment variables for isolated integration tests and run migrations."""
    os.environ["APP_ENV"] = "test"
    os.environ["APP_NAME"] = "NEXORA"
    os.environ["DATABASE_URL"] = test_env_urls["DATABASE_URL"]
    os.environ["REDIS_URL"] = test_env_urls["REDIS_URL"]
    os.environ["JWT_SECRET_KEY"] = test_env_urls["JWT_SECRET_KEY"]
    os.environ["JWT_ALGORITHM"] = "HS256"
    os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "30"
    os.environ["CEO_EMAIL"] = test_env_urls["CEO_EMAIL"]
    os.environ["CEO_FULL_NAME"] = "Test CEO"
    os.environ["CEO_INITIAL_PASSWORD"] = test_env_urls["CEO_INITIAL_PASSWORD"]
    os.environ["CORS_ORIGINS"] = '["http://localhost:3200"]'
    os.environ["LOG_LEVEL"] = "WARNING"

    async def _recreate_test_db() -> None:
        conn = await asyncpg.connect(test_env_urls["ADMIN_DATABASE_URL"])
        try:
            await conn.execute(
                """
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = 'nexora_test' AND pid <> pg_backend_pid()
                """
            )
            await conn.execute("DROP DATABASE IF EXISTS nexora_test")
            await conn.execute("CREATE DATABASE nexora_test")
        finally:
            await conn.close()

        r = aioredis.from_url(test_env_urls["REDIS_URL"])
        try:
            await r.flushdb()
        finally:
            await r.aclose()

    asyncio.run(_recreate_test_db())

    alembic_bin = Path(sys.executable).parent / "alembic"
    res = subprocess.run(
        [str(alembic_bin), "upgrade", "head"],
        cwd=str(API_ROOT),
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Alembic migration failed:\n{res.stdout}\n{res.stderr}")

    from app.core.config import get_settings

    get_settings.cache_clear()
    return test_env_urls


@pytest_asyncio.fixture(scope="function")
async def api_client(configured_test_env: dict[str, str]) -> AsyncGenerator[AsyncClient, None]:
    """Provide an HTTPX AsyncClient backed by the real FastAPI app, DB, and Redis."""
    from app.core.config import get_settings
    from app.database.session import (
        close_db_engine,
        close_redis_client,
        get_session_factory,
        init_db_engine,
    )
    from app.main import create_app
    from app.services.bootstrap_service import bootstrap_initial_data

    get_settings.cache_clear()
    settings = get_settings()
    await close_redis_client()
    await close_db_engine()
    init_db_engine(settings)

    factory = get_session_factory()
    async with factory() as session:
        await bootstrap_initial_data(session, settings)

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

    await close_redis_client()
    await close_db_engine()
