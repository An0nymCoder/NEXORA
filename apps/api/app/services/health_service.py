from __future__ import annotations

import logging
import time

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.database.session import get_redis_client
from app.schemas.health import DependencyHealth, HealthResponse

logger = logging.getLogger(__name__)


async def check_system_health(
    *,
    session: AsyncSession,
    settings: Settings,
) -> HealthResponse:
    """Verify PostgreSQL and Redis connectivity with timing metrics."""
    dependencies: dict[str, DependencyHealth] = {}

    pg_start = time.perf_counter()
    try:
        await session.execute(text("SELECT 1"))
        pg_ms = round((time.perf_counter() - pg_start) * 1000, 2)
        dependencies["postgresql"] = DependencyHealth(status="up", latency_ms=pg_ms)
    except SQLAlchemyError as exc:
        logger.error(
            "PostgreSQL healthcheck failed",
            extra={"extra_data": {"error": type(exc).__name__}},
        )
        dependencies["postgresql"] = DependencyHealth(
            status="down", detail="Database unreachable."
        )

    redis_start = time.perf_counter()
    try:
        redis_client = get_redis_client(settings)
        pong = await redis_client.ping()
        redis_ms = round((time.perf_counter() - redis_start) * 1000, 2)
        dependencies["redis"] = DependencyHealth(
            status="up" if pong else "down",
            latency_ms=redis_ms,
        )
    except RedisError as exc:
        logger.error(
            "Redis healthcheck failed",
            extra={"extra_data": {"error": type(exc).__name__}},
        )
        dependencies["redis"] = DependencyHealth(status="down", detail="Redis unreachable.")

    overall = (
        "healthy"
        if all(dep.status == "up" for dep in dependencies.values())
        else "degraded"
    )
    return HealthResponse(
        status=overall,
        service=settings.APP_NAME,
        environment=settings.APP_ENV,
        dependencies=dependencies,
    )
