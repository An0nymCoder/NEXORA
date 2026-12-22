from __future__ import annotations

import logging
import time

from redis.exceptions import RedisError
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.database.models.event import EventOutbox
from app.database.session import get_redis_client
from app.schemas.health import DependencyHealth, HealthResponse

logger = logging.getLogger(__name__)
OUTBOX_WORKER_HEARTBEAT_KEY = "nexora:outbox_worker:heartbeat"


async def check_system_health(
    *,
    session: AsyncSession,
    settings: Settings,
) -> HealthResponse:
    """Verify PostgreSQL and Redis connectivity plus non-fatal outbox telemetry."""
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
    redis_client = None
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

    # Non-fatal outbox telemetry (does not downgrade overall health if worker is stopped).
    outbox_pending: int | None = None
    outbox_failed: int | None = None
    outbox_worker_alive = False
    if dependencies["postgresql"].status == "up":
        try:
            rows = (
                await session.execute(
                    select(EventOutbox.status, func.count(EventOutbox.id))
                    .where(EventOutbox.status.in_(["pending", "failed"]))
                    .group_by(EventOutbox.status)
                )
            ).all()
            counts = {str(status_val): int(cnt) for status_val, cnt in rows}
            outbox_pending = counts.get("pending", 0)
            outbox_failed = counts.get("failed", 0)
        except SQLAlchemyError as exc:
            logger.debug(
                "Outbox telemetry query skipped",
                extra={"extra_data": {"error": type(exc).__name__}},
            )

    if redis_client is not None and dependencies["redis"].status == "up":
        try:
            outbox_worker_alive = bool(await redis_client.exists(OUTBOX_WORKER_HEARTBEAT_KEY))
        except RedisError:
            outbox_worker_alive = False

    dependencies["outbox_worker"] = DependencyHealth(
        status="up" if outbox_worker_alive else "down",
        detail=(
            f"outbox_pending={outbox_pending}, "
            f"outbox_failed={outbox_failed}, "
            f"outbox_worker_alive={outbox_worker_alive}"
        ),
    )

    overall = (
        "healthy"
        if dependencies["postgresql"].status == "up" and dependencies["redis"].status == "up"
        else "degraded"
    )
    return HealthResponse(
        status=overall,
        service=settings.APP_NAME,
        environment=settings.APP_ENV,
        dependencies=dependencies,
    )
