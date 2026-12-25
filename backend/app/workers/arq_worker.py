"""Unified ARQ Worker Entrypoint managing telemetry and remediation jobs cleanly.

Run with:
    arq app.workers.arq_worker.WorkerSettings
"""

import asyncio
import logging
import os
import socket
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy.exc import OperationalError

from app.core.config import settings, validate_production_security
from app.db.session import SessionLocal, engine
from app.services.remediation_reconciliation import get_remediation_reconciliation_service
from app.services.task_queue import get_arq_redis_settings, mask_redis_url
from app.services.telemetry_job_reaper import get_job_watchdog
from app.workers.remediation_worker import process_remediation_execution_closed_loop
from app.workers.telemetry_worker import process_telemetry_closed_loop

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None

logger = logging.getLogger(__name__)


def build_worker_heartbeat_key(worker_id: str) -> str:
    prefix = getattr(settings, "WORKER_HEARTBEAT_KEY_PREFIX", "rootguard:worker:heartbeat")
    return f"{prefix}:{worker_id}"


async def _worker_heartbeat_loop(
    redis_client: Any,
    heartbeat_key: str,
    interval_seconds: int,
    ttl_seconds: int,
    shutdown_event: asyncio.Event,
) -> None:
    """Periodically refresh this worker instance's liveness key in Redis."""
    try:
        while not shutdown_event.is_set():
            try:
                payload = datetime.now(timezone.utc).isoformat()
                await redis_client.set(heartbeat_key, payload, ex=ttl_seconds)
            except Exception as exc:
                logger.warning("Failed to publish worker heartbeat: %s", type(exc).__name__)
            try:
                await asyncio.wait_for(shutdown_event.wait(), timeout=interval_seconds)
            except asyncio.TimeoutError:
                continue
    except asyncio.CancelledError:
        pass


async def _watchdog_reaper_loop(
    db_factory,
    interval_seconds: int,
    shutdown_event: asyncio.Event,
) -> None:
    """Periodically reap stalled PROCESSING telemetry jobs and expired VERIFYING remediations."""
    watchdog = get_job_watchdog()
    reconciler = get_remediation_reconciliation_service()
    try:
        while not shutdown_event.is_set():
            try:
                with db_factory() as db:
                    watchdog.reap_stuck_processing_jobs(db)
            except Exception as exc:
                logger.warning("Telemetry watchdog sweep failed: %s", type(exc).__name__)
            try:
                with db_factory() as db:
                    await reconciler.reconcile_expired_verifications(db)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Remediation expiration reconciliation sweep failed: %s", type(exc).__name__)
            try:
                with db_factory() as db:
                    await reconciler.reconcile_stalled_executions(db)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Remediation stalled-execution recovery sweep failed: %s", type(exc).__name__)
            try:
                await asyncio.wait_for(shutdown_event.wait(), timeout=interval_seconds)
            except asyncio.TimeoutError:
                continue
    except asyncio.CancelledError:
        pass


async def _wait_for_dependency_ready(
    check_fn,
    *,
    dependency_name: str,
    max_attempts: int,
    base_delay_seconds: float,
) -> Any:
    """Retry transient connectivity errors up to max_attempts; fail fast on config/schema errors."""
    attempts = max(1, int(max_attempts))
    for attempt in range(1, attempts + 1):
        try:
            result = check_fn()
            if asyncio.iscoroutine(result):
                return await result
            return result
        except (OperationalError, ConnectionError, TimeoutError, OSError) as exc:
            if attempt >= attempts:
                raise RuntimeError(
                    f"Worker startup aborted: {dependency_name} remained unavailable after {attempts} attempts ({type(exc).__name__})."
                ) from exc
            delay = min(5.0, max(0.0, float(base_delay_seconds)) * (2 ** (attempt - 1)))
            logger.warning(
                "Transient %s error during worker startup (attempt %d/%d): %s; retrying in %.2fs",
                dependency_name,
                attempt,
                attempts,
                type(exc).__name__,
                delay,
            )
            if delay > 0:
                await asyncio.sleep(delay)


async def startup(ctx: Dict[str, Any]) -> None:
    """Validate production security, verify schema migrations, and register worker heartbeat."""
    validate_production_security(settings)

    from app.main import _ensure_database_migrations

    backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    alembic_ini_path = os.path.join(backend_dir, "migrations", "alembic.ini")
    max_attempts = int(getattr(settings, "WORKER_STARTUP_MAX_ATTEMPTS", 5))
    base_delay = float(getattr(settings, "WORKER_STARTUP_RETRY_BASE_SECONDS", 0.5))

    await _wait_for_dependency_ready(
        lambda: _ensure_database_migrations(engine, alembic_ini_path),
        dependency_name="database/migrations",
        max_attempts=max_attempts,
        base_delay_seconds=base_delay,
    )

    if aioredis is None:
        raise RuntimeError("Worker cannot start: redis asyncio library is not installed.")

    worker_id = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
    heartbeat_key = build_worker_heartbeat_key(worker_id)
    ttl_seconds = int(getattr(settings, "WORKER_HEARTBEAT_TTL_SECONDS", 45))
    heartbeat_interval = int(getattr(settings, "WORKER_HEARTBEAT_INTERVAL_SECONDS", 15))
    watchdog_interval = int(getattr(settings, "WORKER_WATCHDOG_INTERVAL_SECONDS", 60))

    redis_client = aioredis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=float(getattr(settings, "REDIS_CONNECT_TIMEOUT_SECONDS", 2.0)),
        socket_timeout=float(getattr(settings, "REDIS_SOCKET_TIMEOUT_SECONDS", 5.0)),
    )

    async def _register_redis_heartbeat() -> None:
        await redis_client.ping()
        await redis_client.set(heartbeat_key, datetime.now(timezone.utc).isoformat(), ex=ttl_seconds)

    try:
        await _wait_for_dependency_ready(
            _register_redis_heartbeat,
            dependency_name="redis",
            max_attempts=max_attempts,
            base_delay_seconds=base_delay,
        )
    except Exception:
        try:
            await redis_client.aclose()
        except Exception:
            try:
                await redis_client.close()
            except Exception:
                pass
        raise

    shutdown_event = asyncio.Event()
    ctx["worker_id"] = worker_id
    ctx["heartbeat_key"] = heartbeat_key
    ctx["redis_client"] = redis_client
    ctx["shutdown_event"] = shutdown_event
    ctx["heartbeat_task"] = asyncio.create_task(
        _worker_heartbeat_loop(
            redis_client=redis_client,
            heartbeat_key=heartbeat_key,
            interval_seconds=heartbeat_interval,
            ttl_seconds=ttl_seconds,
            shutdown_event=shutdown_event,
        )
    )
    ctx["watchdog_task"] = asyncio.create_task(
        _watchdog_reaper_loop(
            db_factory=SessionLocal,
            interval_seconds=watchdog_interval,
            shutdown_event=shutdown_event,
        )
    )
    logger.info(
        "RootGuard ARQ worker started: worker_id=%s redis=%s",
        worker_id,
        mask_redis_url(settings.REDIS_URL),
    )


async def shutdown(ctx: Dict[str, Any]) -> None:
    """Gracefully cancel worker background loops, deregister heartbeat, and close Redis."""
    shutdown_event: Optional[asyncio.Event] = ctx.get("shutdown_event")
    if shutdown_event is not None:
        shutdown_event.set()

    tasks = [t for t in (ctx.get("heartbeat_task"), ctx.get("watchdog_task")) if t is not None]
    for t in tasks:
        if not t.done():
            t.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)

    redis_client = ctx.get("redis_client")
    heartbeat_key = ctx.get("heartbeat_key")
    if redis_client is not None:
        if heartbeat_key:
            try:
                await redis_client.delete(heartbeat_key)
            except Exception:
                pass
        try:
            await redis_client.aclose()
        except AttributeError:
            try:
                await redis_client.close()
            except Exception:
                pass
        except Exception:
            pass

    logger.info("RootGuard ARQ worker shutdown complete: worker_id=%s", ctx.get("worker_id"))


class WorkerSettings:
    """ARQ Worker configuration supporting both telemetry closed-loop and approved remediation jobs."""

    functions = [process_telemetry_closed_loop, process_remediation_execution_closed_loop]
    redis_settings = get_arq_redis_settings()
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 10
    max_tries = 3
    job_timeout = 300
    keep_result = 300
    health_check_interval = 30
