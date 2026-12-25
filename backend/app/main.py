import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional
from alembic.config import Config
from alembic import command
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.v1 import api_v1_router
from app.core.config import (
    settings,
    is_production_like_environment,
    normalize_database_url,
    validate_production_security,
    validate_secret_strength,
)


def _ensure_database_migrations(engine, alembic_ini_path: str) -> None:
    """Verify or apply Alembic schema migrations without create_all() or stamp() fallbacks."""
    if not os.path.exists(alembic_ini_path):
        raise RuntimeError(f"Alembic configuration file not found at {alembic_ini_path}")

    alembic_cfg = Config(alembic_ini_path)
    resolved_db_url = normalize_database_url(os.getenv("DATABASE_URL")) or settings.DATABASE_URL or ""
    alembic_cfg.set_main_option("sqlalchemy.url", resolved_db_url.replace("%", "%%"))

    script = ScriptDirectory.from_config(alembic_cfg)
    expected_heads = set(script.get_heads())

    with engine.connect() as conn:
        context = MigrationContext.configure(conn)
        current_heads = set(context.get_current_heads())

    if is_production_like_environment(settings.ENVIRONMENT):
        if not expected_heads or current_heads != expected_heads:
            raise RuntimeError(
                "Database schema is not at Alembic head "
                f"(current={sorted(current_heads)}, expected={sorted(expected_heads)}). "
                "Run 'alembic -c migrations/alembic.ini upgrade head' before starting the application."
            )
        return

    if current_heads != expected_heads:
        command.upgrade(alembic_cfg, "head")


async def _workerless_remediation_reconciliation_loop(
    db_factory,
    *,
    interval_seconds: float,
    batch_size: int,
    shutdown_event: asyncio.Event,
) -> None:
    """Bounded periodic expiration reconciliation when async ARQ workers are disabled."""
    from app.services.remediation_reconciliation import get_remediation_reconciliation_service

    reconciler = get_remediation_reconciliation_service()
    try:
        while not shutdown_event.is_set():
            try:
                await asyncio.wait_for(shutdown_event.wait(), timeout=interval_seconds)
            except asyncio.TimeoutError:
                pass
            if shutdown_event.is_set():
                break
            try:
                with db_factory() as db:
                    await reconciler.reconcile_expired_verifications(db, batch_size=batch_size)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Worker-less remediation reconciliation sweep failed (%s)",
                    type(exc).__name__,
                )
            try:
                with db_factory() as db:
                    await reconciler.reconcile_stalled_executions(db, batch_size=batch_size)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Worker-less remediation stalled-execution sweep failed (%s)",
                    type(exc).__name__,
                )
    except asyncio.CancelledError:
        pass


def start_workerless_remediation_reconciliation(
    db_factory,
    *,
    interval_seconds: Optional[float] = None,
    batch_size: Optional[int] = None,
) -> tuple[asyncio.Event, asyncio.Task]:
    """Start periodic expired-verification reconciliation on the active event loop."""
    eff_interval = float(
        interval_seconds
        if interval_seconds is not None
        else getattr(settings, "REMEDIATION_RECONCILIATION_INTERVAL_SECONDS", 15)
    )
    eff_batch = int(
        batch_size
        if batch_size is not None
        else getattr(settings, "REMEDIATION_RECONCILIATION_BATCH_SIZE", 25)
    )
    shutdown_event = asyncio.Event()
    task = asyncio.create_task(
        _workerless_remediation_reconciliation_loop(
            db_factory,
            interval_seconds=max(0.01, eff_interval),
            batch_size=eff_batch,
            shutdown_event=shutdown_event,
        )
    )
    return shutdown_event, task


async def stop_workerless_remediation_reconciliation(
    shutdown_event: Optional[asyncio.Event],
    task: Optional[asyncio.Task],
) -> None:
    """Signal graceful exit, cancel if stalled, and await worker-less reconciliation cleanup."""
    if shutdown_event is not None:
        shutdown_event.set()
    if task is not None:
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=2.0)
        except asyncio.TimeoutError:
            if not task.done():
                task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_production_security(settings)

    from app.db.session import SessionLocal, engine

    backend_dir = os.path.dirname(os.path.dirname(__file__))
    alembic_ini_path = os.path.join(backend_dir, "migrations", "alembic.ini")
    _ensure_database_migrations(engine, alembic_ini_path)

    # Idempotently seed default demo user only in non-production environments
    if not is_production_like_environment(settings.ENVIRONMENT):
        try:
            from app.db.init_db import init_demo_user
            with SessionLocal() as db_session:
                init_demo_user(db_session)
        except Exception as e:
            print(f"Demo user init note: {e}")

    # Idempotently provision strictly read-only public demo account only when explicitly enabled
    if bool(getattr(settings, "ENABLE_PUBLIC_DEMO_ACCOUNT", False)):
        from app.db.init_db import init_public_demo_account
        with SessionLocal() as db_session:
            init_public_demo_account(db_session)

    rec_shutdown_event: Optional[asyncio.Event] = None
    rec_task: Optional[asyncio.Task] = None
    if not bool(getattr(settings, "ENABLE_ASYNC_WORKERS", False)):
        rec_shutdown_event, rec_task = start_workerless_remediation_reconciliation(SessionLocal)

    try:
        yield
    finally:
        await stop_workerless_remediation_reconciliation(rec_shutdown_event, rec_task)
        from app.services.task_queue import close_task_queue_service
        await close_task_queue_service()


from fastapi.openapi.utils import get_openapi

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    openapi_url="/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        routes=app.routes,
    )
    openapi_schema["components"]["securitySchemes"] = {
        "OAuth2PasswordBearer": {
            "type": "oauth2",
            "flows": {
                "password": {
                    "tokenUrl": f"{settings.API_V1_STR}/auth/login",
                    "scopes": {}
                }
            }
        },
        "HTTPBearer": {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT"
        }
    }
    app.openapi_schema = openapi_schema
    return app.openapi_schema

app.openapi = custom_openapi

# Format CORS origins ensuring no trailing slashes
cors_origins = [str(origin).rstrip("/") for origin in settings.BACKEND_CORS_ORIGINS]

# Set up CORS middleware with explicit allowed origins, methods, and headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-Request-ID",
        "Last-Event-ID",
        "X-Demo-Mode",
    ],
    expose_headers=["X-Request-ID", "Retry-After"],
)


def is_trusted_https_request(request, cfg=settings) -> bool:
    """Return True only when HTTPS is indicated by the transport or an explicitly trusted proxy peer."""
    if getattr(request.url, "scheme", "").lower() == "https":
        return True

    if not getattr(cfg, "TRUST_X_FORWARDED_PROTO", False):
        return False

    client_host = getattr(getattr(request, "client", None), "host", None)
    if not client_host:
        return False

    raw_allowed = getattr(cfg, "FORWARDED_ALLOW_IPS", "127.0.0.1") or ""
    allowed_set = {
        entry.strip() for entry in raw_allowed.split(",") if entry.strip() and entry.strip() != "*"
    }
    if client_host not in allowed_set:
        return False

    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return forwarded_proto == "https"


def apply_security_headers(
    headers: dict,
    *,
    path: str,
    is_https: bool,
    prod_like: bool,
) -> None:
    """Attach defensive HTTP response headers; apply HSTS only when HTTPS is active."""
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if path.startswith("/api/") and "events/stream" not in path:
        headers.setdefault("Cache-Control", "no-store")
    if prod_like and is_https:
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")


@app.middleware("http")
async def security_headers_middleware(request, call_next):
    response = await call_next(request)
    is_https = is_trusted_https_request(request, settings)
    apply_security_headers(
        response.headers,
        path=request.url.path,
        is_https=is_https,
        prod_like=is_production_like_environment(getattr(settings, "ENVIRONMENT", "development")),
    )
    return response

# Include API v1 routes
app.include_router(api_v1_router, prefix=settings.API_V1_STR)


logger = logging.getLogger(__name__)


@app.get("/health", tags=["System"])
def health_check() -> dict[str, str]:
    """Liveness healthcheck endpoint indicating service status."""
    return {
        "status": "ok",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/ready", tags=["System"])
def basic_readiness_check(db: Session = Depends(get_db)) -> dict[str, str]:
    """Readiness healthcheck endpoint verifying database connectivity."""
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "ready",
            "database": "connected",
            "service": settings.PROJECT_NAME,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as e:
        logger.warning("Database readiness check failed (%s)", type(e).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection unavailable.",
        )


def _evaluate_secret_status(
    raw_secret: str | None, secret_name: str, prod_like: bool, dev_missing_status: str
) -> str:
    """Evaluate cryptographic secret readiness without revealing secret material."""
    has_value = bool(raw_secret and str(raw_secret).strip())
    if prod_like:
        if not has_value:
            return "UNCONFIGURED"
        try:
            validate_secret_strength(raw_secret, secret_name)
            return "configured"
        except ValueError:
            return "INVALID"
    return "configured" if has_value else dev_missing_status


def evaluate_signing_readiness(cfg=settings) -> dict[str, object]:
    """Return signing configuration readiness statuses for JWT and governance HMAC."""
    prod_like = is_production_like_environment(getattr(cfg, "ENVIRONMENT", "development"))
    hmac_status = _evaluate_secret_status(
        getattr(cfg, "GOVERNANCE_HMAC_SECRET", None),
        "GOVERNANCE_HMAC_SECRET",
        prod_like,
        "configured (dev fallback)",
    )
    jwt_status = _evaluate_secret_status(
        getattr(cfg, "SECRET_KEY", None),
        "SECRET_KEY",
        prod_like,
        "UNCONFIGURED",
    )
    return {
        "jwt_signing": jwt_status,
        "governance_hmac_signing": hmac_status,
        "signing_ready": (
            hmac_status not in {"UNCONFIGURED", "INVALID"}
            and jwt_status not in {"UNCONFIGURED", "INVALID"}
        ),
    }


def combine_readiness_status(
    db_status: str,
    signing: dict[str, object],
    queue_health: dict[str, object],
) -> bool:
    """Compute overall readiness from DB, cryptographic signing, and Redis/worker infrastructure."""
    return (
        (db_status == "healthy")
        and bool(signing.get("signing_ready"))
        and bool(queue_health.get("infrastructure_ready"))
    )


@app.get(f"{settings.API_V1_STR}/health/readiness", tags=["System"])
async def enterprise_readiness_check(db: Session = Depends(get_db)):
    """Enterprise readiness healthcheck verifying PostgreSQL, Redis, ARQ Queue, and Workers without secret exposure."""
    db_status = "healthy"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "unhealthy"

    from app.services.task_queue import evaluate_queue_readiness, get_task_queue_service

    queue_health = await evaluate_queue_readiness(settings, get_task_queue_service())
    signing = evaluate_signing_readiness(settings)
    is_ready = combine_readiness_status(db_status, signing, queue_health)
    status_code = status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE

    from fastapi.responses import JSONResponse
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if is_ready else "unhealthy",
            "database": db_status,
            "redis": queue_health["redis"],
            "queue": queue_health["queue"],
            "workers": queue_health["workers"],
            "jwt_signing": signing["jwt_signing"],
            "governance_hmac_signing": signing["governance_hmac_signing"],
            "service": settings.PROJECT_NAME,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )
