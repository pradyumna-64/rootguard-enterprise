"""Task Queue Service for ARQ background jobs with production queue & worker reliability checks."""

import logging
from typing import Any, Dict, Optional
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

from app.core.config import is_production_like_environment, settings

try:
    from arq import create_pool
    from arq.connections import RedisSettings
except ImportError:
    create_pool = None
    RedisSettings = None

logger = logging.getLogger(__name__)

DEFAULT_ARQ_QUEUE_NAME = "arq:queue"


class QueueUnavailableException(Exception):
    """Raised when the Redis/ARQ processing queue or worker infrastructure cannot accept work."""


class QueueFullException(QueueUnavailableException):
    """Raised when queued backlog reaches configured MAX_TELEMETRY_QUEUE_DEPTH backpressure ceiling."""


class WorkerUnavailableException(QueueUnavailableException):
    """Raised when no active background worker heartbeat is detected while worker enforcement is enabled."""


def mask_redis_url(dsn: Optional[str]) -> str:
    """Return Redis URL with password masked so credentials never appear in logs or errors."""
    if not dsn:
        return "<unset>"
    try:
        parsed = urlsplit(dsn)
        if parsed.password is not None:
            user = parsed.username or ""
            auth = f"{user}:***@" if user else ":***@"
            host = parsed.hostname or ""
            port = f":{parsed.port}" if parsed.port else ""
            return urlunsplit((parsed.scheme, f"{auth}{host}{port}", parsed.path, parsed.query, ""))
        return dsn
    except Exception:
        return "<masked-redis-url>"


def get_arq_redis_settings(redis_url: Optional[str] = None) -> Optional[Any]:
    """Build ARQ RedisSettings object from DSN with explicit connect timeouts.

    Returns None only when the optional `arq` package is unavailable in local dev/test.
    """
    if RedisSettings is None:
        return None
    dsn = redis_url or settings.REDIS_URL
    # arq's RedisSettings.from_dsn(dsn) accepts only the DSN string; timeout/retry fields live on the dataclass.
    redis_settings = RedisSettings.from_dsn(dsn)
    redis_settings.conn_timeout = float(getattr(settings, "REDIS_CONNECT_TIMEOUT_SECONDS", 2.0))
    redis_settings.conn_retries = 1
    return redis_settings


class TaskQueueService:
    """Service orchestrating background ARQ job enqueueing, backpressure, and queue readiness."""

    def __init__(self, queue_name: str = DEFAULT_ARQ_QUEUE_NAME):
        self.queue_name = queue_name
        self.redis_settings = get_arq_redis_settings(settings.REDIS_URL)
        self._pool: Optional[Any] = None

    async def _get_pool(self) -> Any:
        if create_pool is None or self.redis_settings is None:
            raise QueueUnavailableException(
                "Production queue service unavailable: ARQ/Redis dependencies are not installed."
            )
        if self._pool is None:
            self._pool = await create_pool(self.redis_settings)
        return self._pool

    async def close(self) -> None:
        """Close the managed ARQ Redis connection pool cleanly."""
        if self._pool is not None:
            pool = self._pool
            self._pool = None
            try:
                await pool.close()
            except Exception:
                pass

    async def _reset_pool(self) -> None:
        await self.close()

    async def count_active_workers(self, pool: Any) -> int:
        """Count active worker heartbeats stored in Redis without blocking KEYS scans."""
        prefix = getattr(settings, "WORKER_HEARTBEAT_KEY_PREFIX", "rootguard:worker:heartbeat")
        pattern = f"{prefix}:*"
        count = 0
        cursor = 0
        while True:
            cursor, keys = await pool.scan(cursor=cursor, match=pattern, count=100)
            count += len(keys)
            if cursor == 0 or cursor == b"0":
                break
        return count

    async def verify_queue_ready(self) -> tuple[Any, int, int]:
        """Verify Redis reachability, queue capacity, and active workers when required.

        Returns `(pool, queue_depth, active_workers)`.
        Raises QueueUnavailableException / QueueFullException / WorkerUnavailableException.
        """
        try:
            pool = await self._get_pool()
            await pool.ping()
            depth = int(await pool.llen(self.queue_name))
            max_depth = int(getattr(settings, "MAX_TELEMETRY_QUEUE_DEPTH", 10000))
            if depth >= max_depth:
                raise QueueFullException(
                    f"Telemetry processing queue is at capacity ({depth}/{max_depth}). Please retry shortly."
                )

            active_workers = await self.count_active_workers(pool)
            require_worker = bool(getattr(settings, "REQUIRE_ACTIVE_WORKER_FOR_INGEST", False))
            if require_worker and active_workers < 1:
                raise WorkerUnavailableException(
                    "No active background workers detected. Telemetry cannot be accepted right now."
                )

            return pool, depth, active_workers
        except QueueUnavailableException:
            raise
        except Exception as exc:
            await self._reset_pool()
            raise QueueUnavailableException(
                f"Production queue service unavailable ({type(exc).__name__})."
            ) from exc

    async def enqueue_telemetry_job(
        self,
        event_id: UUID,
        organization_id: UUID,
        latency_ms: Optional[float] = None,
        status_code: Optional[int] = None,
        error_count: Optional[int] = None,
        trace_id: Optional[str] = None,
        request_id: Optional[str] = None,
    ) -> bool:
        """Enqueue closed-loop telemetry processing job.

        Returns True on confirmed enqueue into Redis ARQ.
        Returns False ONLY when ENABLE_ASYNC_WORKERS is False (local dev sync execution mode).
        Raises QueueUnavailableException (or QueueFullException / WorkerUnavailableException)
        whenever async workers are enabled and Redis/queue/workers cannot accept the job.
        """
        if not getattr(settings, "ENABLE_ASYNC_WORKERS", False):
            return False

        try:
            pool, _, _ = await self.verify_queue_ready()
            job_id = f"job-{str(event_id)}"
            job = await pool.enqueue_job(
                "process_telemetry_closed_loop",
                str(event_id),
                str(organization_id),
                latency_ms,
                status_code,
                error_count,
                _job_id=job_id,
            )
            if job is None:
                # ARQ returns None when _job_id already exists in Redis (duplicate submission)
                existing_exists = await pool.exists(f"arq:job:{job_id}")
                if not existing_exists:
                    raise QueueUnavailableException(
                        f"Queue did not accept telemetry job '{job_id}'."
                    )
                logger.info(
                    "Telemetry job already queued in Redis: job_id=%s trace_id=%s request_id=%s",
                    job_id,
                    trace_id,
                    request_id,
                )
            else:
                logger.debug(
                    "Enqueued telemetry job: job_id=%s trace_id=%s request_id=%s",
                    job_id,
                    trace_id,
                    request_id,
                )
            return True
        except QueueUnavailableException:
            raise
        except Exception as exc:
            await self._reset_pool()
            logger.error(
                "Failed to enqueue telemetry job to Redis ARQ (%s): %s",
                mask_redis_url(settings.REDIS_URL),
                type(exc).__name__,
            )
            raise QueueUnavailableException(
                f"Production queue service unavailable ({type(exc).__name__})."
            ) from exc

    async def enqueue_remediation_execution_job(
        self,
        execution_id: str,
        organization_id: UUID,
        retry_count: int = 0,
    ) -> bool:
        """Enqueue remediation execution job to Redis ARQ."""
        if not getattr(settings, "ENABLE_ASYNC_WORKERS", False):
            return False

        try:
            pool, _, _ = await self.verify_queue_ready()
            job_id = (
                f"rem-job-{execution_id}-retry-{retry_count}"
                if retry_count > 0
                else f"rem-job-{execution_id}"
            )
            job = await pool.enqueue_job(
                "process_remediation_execution_closed_loop",
                execution_id,
                str(organization_id),
                _job_id=job_id,
            )
            if job is None and not await pool.exists(f"arq:job:{job_id}"):
                raise QueueUnavailableException(
                    f"Queue did not accept remediation job '{job_id}'."
                )
            return True
        except QueueUnavailableException:
            raise
        except Exception as exc:
            await self._reset_pool()
            logger.error(
                "Failed to enqueue remediation job to Redis ARQ (%s): %s",
                mask_redis_url(settings.REDIS_URL),
                type(exc).__name__,
            )
            raise QueueUnavailableException(
                f"Production queue service unavailable ({type(exc).__name__})."
            ) from exc


async def evaluate_queue_readiness(cfg=settings, queue_svc: Optional[TaskQueueService] = None) -> Dict[str, Any]:
    """Evaluate Redis, ARQ queue, and worker availability for /api/v1/health/readiness."""
    prod_like = is_production_like_environment(getattr(cfg, "ENVIRONMENT", "development"))
    async_enabled = bool(getattr(cfg, "ENABLE_ASYNC_WORKERS", False))
    require_worker = bool(getattr(cfg, "REQUIRE_ACTIVE_WORKER_FOR_INGEST", False))
    redis_required = prod_like or async_enabled

    if not async_enabled and not require_worker:
        # Explicit synchronous mode (local dev fallback or single-instance synchronous demo):
        # probe Redis opportunistically without falsely reporting Redis or workers healthy when absent.
        queue_label = "sync (single-instance)" if prod_like else "sync (dev fallback)"
        disabled_worker_label = "disabled (sync mode)" if prod_like else "optional (sync dev)"
        unavailable_redis_label = "unavailable (sync mode)" if prod_like else "unavailable (dev sync fallback)"
        svc = queue_svc or TaskQueueService()
        try:
            pool = await svc._get_pool()
            await pool.ping()
            active_workers = await svc.count_active_workers(pool)
            return {
                "redis": "healthy",
                "queue": queue_label,
                "workers": f"healthy ({active_workers} active)" if active_workers > 0 else disabled_worker_label,
                "infrastructure_ready": True,
            }
        except Exception:
            return {
                "redis": unavailable_redis_label,
                "queue": queue_label,
                "workers": disabled_worker_label,
                "infrastructure_ready": True,
            }
        finally:
            if queue_svc is None:
                await svc.close()

    svc = queue_svc or TaskQueueService()
    try:
        pool = await svc._get_pool()
        await pool.ping()
        depth = int(await pool.llen(svc.queue_name))
        max_depth = int(getattr(cfg, "MAX_TELEMETRY_QUEUE_DEPTH", 10000))
        queue_ok = depth < max_depth
        active_workers = await svc.count_active_workers(pool)

        if not async_enabled and require_worker:
            return {
                "redis": "healthy",
                "queue": "UNAVAILABLE",
                "queue_depth": depth,
                "workers": "UNAVAILABLE",
                "active_workers": active_workers,
                "infrastructure_ready": False,
            }

        workers_required = async_enabled and (prod_like or require_worker)
        workers_ok = (not workers_required) or (active_workers >= 1)

        return {
            "redis": "healthy",
            "queue": "healthy" if queue_ok else "FULL",
            "queue_depth": depth,
            "workers": f"healthy ({active_workers} active)" if workers_ok else "UNAVAILABLE",
            "active_workers": active_workers,
            "infrastructure_ready": queue_ok and workers_ok,
        }
    except Exception:
        return {
            "redis": "UNAVAILABLE" if redis_required else "unavailable",
            "queue": "UNAVAILABLE",
            "workers": "UNAVAILABLE" if (async_enabled or require_worker) else "inactive",
            "infrastructure_ready": False,
        }
    finally:
        if queue_svc is None:
            await svc.close()


_task_queue_singleton: Optional[TaskQueueService] = None


def get_task_queue_service() -> TaskQueueService:
    """Return shared TaskQueueService singleton reusing a managed Redis pool."""
    global _task_queue_singleton
    if _task_queue_singleton is None:
        _task_queue_singleton = TaskQueueService()
    return _task_queue_singleton


async def close_task_queue_service() -> None:
    """Close the shared TaskQueueService pool on application shutdown."""
    global _task_queue_singleton
    if _task_queue_singleton is not None:
        await _task_queue_singleton.close()
        _task_queue_singleton = None
