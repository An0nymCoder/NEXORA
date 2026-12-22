"""Independent Transactional Outbox publisher worker for NEXORA.

Polls PostgreSQL `event_outbox` with `FOR UPDATE SKIP LOCKED`, publishes pending
events to Redis Pub/Sub with exponential backoff, and marks permanently failed
entries after `OUTBOX_MAX_ATTEMPTS`.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1] / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from redis.exceptions import RedisError  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.logging import configure_logging, redact_text  # noqa: E402
from app.database.session import (  # noqa: E402
    close_db_engine,
    close_redis_client,
    get_redis_client,
    get_session_factory,
)
from app.modules.events.outbox import OutboxService  # noqa: E402

logger = logging.getLogger("nexora.outbox_worker")
HEARTBEAT_KEY = "nexora:outbox_worker:heartbeat"


@dataclass(slots=True)
class OutboxWorkerHealth:
    started_at: str | None = None
    last_tick_at: str | None = None
    last_success_at: str | None = None
    iterations: int = 0
    total_claimed: int = 0
    failed_total: int = 0
    consecutive_errors: int = 0
    running: bool = False

    def snapshot(self) -> dict[str, object]:
        return asdict(self)


_worker_health = OutboxWorkerHealth()


def get_worker_health() -> dict[str, object]:
    return _worker_health.snapshot()


async def _write_heartbeat(settings, timestamp_iso: str) -> None:
    try:
        client = get_redis_client(settings)
        await client.set(
            HEARTBEAT_KEY,
            timestamp_iso,
            ex=settings.OUTBOX_WORKER_HEARTBEAT_TTL_SECONDS,
        )
    except RedisError as exc:
        logger.debug(
            "Outbox worker heartbeat write skipped",
            extra={"extra_data": {"error": type(exc).__name__}},
        )


async def run_once() -> int:
    settings = get_settings()
    factory = get_session_factory()
    result = await OutboxService.process_batch_two_phase(factory, settings=settings)
    return result.claimed


async def run_worker_loop(
    stop_event: asyncio.Event | None = None,
    *,
    max_iterations: int | None = None,
) -> None:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    stop = stop_event or asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass

    logger.info("Starting NEXORA Transactional Outbox worker")
    factory = get_session_factory()
    _worker_health.started_at = datetime.now(UTC).isoformat()
    _worker_health.running = True
    _worker_health.consecutive_errors = 0

    try:
        while not stop.is_set():
            if max_iterations is not None and _worker_health.iterations >= max_iterations:
                break
            claimed = 0
            now_iso = datetime.now(UTC).isoformat()
            _worker_health.last_tick_at = now_iso
            _worker_health.iterations += 1
            await _write_heartbeat(settings, now_iso)
            try:
                result = await OutboxService.process_batch_two_phase(factory, settings=settings)
                claimed = result.claimed
                _worker_health.total_claimed += claimed
                if result.failed > 0:
                    _worker_health.failed_total += result.failed
                    _worker_health.consecutive_errors += 1
                else:
                    _worker_health.last_success_at = datetime.now(UTC).isoformat()
                    _worker_health.consecutive_errors = 0
            except Exception as exc:
                _worker_health.consecutive_errors += 1
                logger.error(
                    "Outbox worker iteration failed",
                    extra={
                        "extra_data": {
                            "error": type(exc).__name__,
                            "detail": redact_text(str(exc))[:300],
                            "consecutive_errors": _worker_health.consecutive_errors,
                        }
                    },
                )

            if claimed == 0:
                try:
                    await asyncio.wait_for(
                        stop.wait(), timeout=settings.OUTBOX_POLL_INTERVAL_SECONDS
                    )
                except TimeoutError:
                    pass
    finally:
        _worker_health.running = False
        await close_redis_client()
        await close_db_engine()

    logger.info("NEXORA Transactional Outbox worker stopped cleanly")


if __name__ == "__main__":
    asyncio.run(run_worker_loop())
