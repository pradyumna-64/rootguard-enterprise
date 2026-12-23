"""Pytest Test Configuration and Fixtures with SQLite In-Memory Database and Strict Test Isolation."""

import asyncio
import functools
import logging
import threading
import time
from contextlib import asynccontextmanager
from typing import Any, Callable, Generator, List, Optional, Set, Tuple
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.api.deps as api_deps
import app.api.v1.governance as governance_module
import app.db.session as db_session_module
import app.workers.remediation_worker as remediation_worker
import app.workers.telemetry_worker as telemetry_worker
from app.api.deps import get_db
from app.core.config import settings
from app.db.session import Base
from app.main import app
from app.services.distributed_event_broker import DistributedEventBroker, get_distributed_broker

logger = logging.getLogger("rootguard.test.isolation")

# 1. Test database engine (StaticPool ensures all test threads/tasks share the in-memory SQLite DB)
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 2. Narrowly scoped RootGuard closed-loop test task registry with thread synchronization
_ROOTGUARD_CORO_NAMES = {
    "_start_heartbeat_loop",
    "_start_remediation_heartbeat_loop",
    "process_remediation_execution_closed_loop",
    "publish_event",
}

_registry_lock = threading.Lock()
_tracked_tasks: Set[asyncio.Task] = set()
_unresolved_tasks: List[str] = []
_ROOTGUARD_CODE_OBJECTS: Set[Any] = set()
_environment_poisoned: bool = False
_poison_reason: str = ""


def _check_and_mark_poisoned() -> None:
    """Check if environment is already poisoned or if pending/unresolved tasks remain from previous tests.
    Raises RuntimeError immediately to fail-fast before allowing fixture setup or test execution.
    """
    global _environment_poisoned, _poison_reason
    with _registry_lock:
        if _environment_poisoned:
            raise RuntimeError(f"Test environment is poisoned from previous failure: {_poison_reason}")

        pending = [t for t in _tracked_tasks if not t.done()]
        if _unresolved_tasks or pending:
            _environment_poisoned = True
            unresolved_names = list(_unresolved_tasks) + [
                getattr(getattr(t, "get_coro", lambda: None)(), "__name__", str(t))
                for t in pending
            ]
            _poison_reason = f"Active background or unresolved tasks detected before test setup: {unresolved_names}"
            raise RuntimeError(f"Test environment is poisoned: {_poison_reason}")


def _poison_environment(reason: str) -> None:
    """Mark the test environment permanently poisoned across threads."""
    global _environment_poisoned, _poison_reason
    with _registry_lock:
        _environment_poisoned = True
        _poison_reason = reason
        logger.critical(f"TEST ENVIRONMENT POISONED: {reason}")


def _safe_restore(action: Callable[[], None], description: str, errors: List[Tuple[str, Exception]]) -> None:
    """Execute a restoration action exception-safely, recording errors without aborting remaining steps."""
    try:
        action()
    except Exception as exc:
        errors.append((description, exc))
        logger.error(f"Failed restoring {description}: {exc}", exc_info=True)


@pytest.fixture(scope="function", autouse=True)
def test_isolation() -> Generator[None, None, None]:
    """Function-scoped autouse fixture enforcing strict, exception-safe test isolation:
    1. Pre-test poisoned-state check to fail-fast if previous tests leaked tasks or failed cleanup.
    2. Atomic rollback stack tracking each applied modification in sequence.
    3. Partial-setup safety: rolls back applied modifications in reverse order if setup fails partway.
    4. Worker coroutine instrumentation preserving exact signatures, with code object registration.
    5. Teardown protection: refuses to restore module-level references if tasks remain unresolved,
       preventing active background tasks from escaping to real PostgreSQL or Redis.
    6. Safe reverse-order restoration of all snapshots when test cleanup is clean.
    """
    # 1. Pre-test poisoned-state check (fail-fast before doing any work)
    _check_and_mark_poisoned()

    # Reset task state only after confirming zero active tasks remain
    with _registry_lock:
        _tracked_tasks.clear()
        _unresolved_tasks.clear()
        _ROOTGUARD_CODE_OBJECTS.clear()

    rollback_stack: List[Tuple[Callable[[], None], str]] = []

    try:
        # --- 2. SNAPSHOT AND APPLY TEST ISOLATION BINDINGS ---
        orig_async = getattr(settings, "ENABLE_ASYNC_WORKERS", False)
        settings.ENABLE_ASYNC_WORKERS = False
        rollback_stack.append((
            lambda: setattr(settings, "ENABLE_ASYNC_WORKERS", orig_async),
            "settings.ENABLE_ASYNC_WORKERS"
        ))

        orig_engine = db_session_module.engine
        db_session_module.engine = engine
        rollback_stack.append((
            lambda: setattr(db_session_module, "engine", orig_engine),
            "db_session_module.engine"
        ))

        orig_session_local = db_session_module.SessionLocal
        db_session_module.SessionLocal = TestingSessionLocal
        rollback_stack.append((
            lambda: setattr(db_session_module, "SessionLocal", orig_session_local),
            "db_session_module.SessionLocal"
        ))

        if hasattr(api_deps, "SessionLocal"):
            orig_deps_session_local = api_deps.SessionLocal
            api_deps.SessionLocal = TestingSessionLocal
            rollback_stack.append((
                lambda: setattr(api_deps, "SessionLocal", orig_deps_session_local),
                "api_deps.SessionLocal"
            ))

        if hasattr(telemetry_worker, "SessionLocal"):
            orig_telemetry_session_local = telemetry_worker.SessionLocal
            telemetry_worker.SessionLocal = TestingSessionLocal
            rollback_stack.append((
                lambda: setattr(telemetry_worker, "SessionLocal", orig_telemetry_session_local),
                "telemetry_worker.SessionLocal"
            ))

        if hasattr(remediation_worker, "SessionLocal"):
            orig_remediation_session_local = remediation_worker.SessionLocal
            remediation_worker.SessionLocal = TestingSessionLocal
            rollback_stack.append((
                lambda: setattr(remediation_worker, "SessionLocal", orig_remediation_session_local),
                "remediation_worker.SessionLocal"
            ))

        # Redis broker mocking
        orig_get_redis = DistributedEventBroker._get_redis
        async def _mock_get_redis(self):
            return None
        DistributedEventBroker._get_redis = _mock_get_redis
        rollback_stack.append((
            lambda: setattr(DistributedEventBroker, "_get_redis", orig_get_redis),
            "DistributedEventBroker._get_redis"
        ))

        broker = get_distributed_broker()
        orig_redis_client = broker._redis_client
        broker._redis_client = None
        rollback_stack.append((
            lambda: setattr(broker, "_redis_client", orig_redis_client),
            "broker._redis_client"
        ))

        orig_replay_buffer = dict(broker._local_replay_buffer)
        broker._local_replay_buffer = {}
        rollback_stack.append((
            lambda: setattr(broker, "_local_replay_buffer", orig_replay_buffer),
            "broker._local_replay_buffer"
        ))

        orig_subscribers = dict(broker._local_subscribers)
        broker._local_subscribers = {}
        rollback_stack.append((
            lambda: setattr(broker, "_local_subscribers", orig_subscribers),
            "broker._local_subscribers"
        ))

        # --- 3. WRAP ROOTGUARD COROUTINES & REGISTER CODE OBJECTS ---
        orig_telemetry_hb = telemetry_worker._start_heartbeat_loop
        @functools.wraps(orig_telemetry_hb)
        async def _wrapped_telemetry_heartbeat(*args: Any, **kwargs: Any) -> Any:
            current = asyncio.current_task()
            if current:
                with _registry_lock:
                    _tracked_tasks.add(current)
            try:
                return await orig_telemetry_hb(*args, **kwargs)
            finally:
                if current:
                    with _registry_lock:
                        _tracked_tasks.discard(current)

        telemetry_worker._start_heartbeat_loop = _wrapped_telemetry_heartbeat
        rollback_stack.append((
            lambda: setattr(telemetry_worker, "_start_heartbeat_loop", orig_telemetry_hb),
            "telemetry_worker._start_heartbeat_loop"
        ))

        orig_remediation_hb = remediation_worker._start_remediation_heartbeat_loop
        @functools.wraps(orig_remediation_hb)
        async def _wrapped_remediation_heartbeat(*args: Any, **kwargs: Any) -> Any:
            current = asyncio.current_task()
            if current:
                with _registry_lock:
                    _tracked_tasks.add(current)
            try:
                return await orig_remediation_hb(*args, **kwargs)
            finally:
                if current:
                    with _registry_lock:
                        _tracked_tasks.discard(current)

        remediation_worker._start_remediation_heartbeat_loop = _wrapped_remediation_heartbeat
        rollback_stack.append((
            lambda: setattr(remediation_worker, "_start_remediation_heartbeat_loop", orig_remediation_hb),
            "remediation_worker._start_remediation_heartbeat_loop"
        ))

        orig_remediation_exec = remediation_worker.process_remediation_execution_closed_loop
        @functools.wraps(orig_remediation_exec)
        async def _wrapped_remediation_exec(*args: Any, **kwargs: Any) -> Any:
            current = asyncio.current_task()
            if current:
                with _registry_lock:
                    _tracked_tasks.add(current)
            try:
                return await orig_remediation_exec(*args, **kwargs)
            finally:
                if current:
                    with _registry_lock:
                        _tracked_tasks.discard(current)

        remediation_worker.process_remediation_execution_closed_loop = _wrapped_remediation_exec
        rollback_stack.append((
            lambda: setattr(remediation_worker, "process_remediation_execution_closed_loop", orig_remediation_exec),
            "remediation_worker.process_remediation_execution_closed_loop"
        ))

        if hasattr(governance_module, "process_remediation_execution_closed_loop"):
            orig_gov_remediation_exec = governance_module.process_remediation_execution_closed_loop
            governance_module.process_remediation_execution_closed_loop = _wrapped_remediation_exec
            rollback_stack.append((
                lambda: setattr(governance_module, "process_remediation_execution_closed_loop", orig_gov_remediation_exec),
                "governance_module.process_remediation_execution_closed_loop"
            ))

        # Register code objects under registry lock for defense-in-depth matching
        with _registry_lock:
            for fn in (
                orig_telemetry_hb,
                orig_remediation_hb,
                orig_remediation_exec,
                _wrapped_telemetry_heartbeat,
                _wrapped_remediation_heartbeat,
                _wrapped_remediation_exec,
            ):
                code = getattr(fn, "__code__", None)
                if code is not None:
                    _ROOTGUARD_CODE_OBJECTS.add(code)

    except BaseException as setup_err:
        logger.error(
            f"Test isolation setup failed partway: {setup_err}. Rolling back applied changes in reverse order.",
            exc_info=True,
        )
        rollback_errors: List[Tuple[str, Exception]] = []
        for undo_action, desc in reversed(rollback_stack):
            _safe_restore(undo_action, desc, rollback_errors)
        _poison_environment(f"Test isolation setup failed partway: {setup_err}")
        if rollback_errors:
            err_summary = "; ".join(f"{d}: {e}" for d, e in rollback_errors)
            raise RuntimeError(f"Setup failed ({setup_err}) and rollback encountered errors: {err_summary}") from setup_err
        raise

    test_exc: Any = None
    try:
        yield
    except BaseException as exc:
        test_exc = exc
        raise
    finally:
        # Check unresolved tasks BEFORE restoring any references!
        with _registry_lock:
            pending_tasks = [t for t in _tracked_tasks if not t.done()]
            unresolved = list(_unresolved_tasks)

        if unresolved or pending_tasks:
            unresolved_names = unresolved + [
                getattr(getattr(t, "get_coro", lambda: None)(), "__name__", str(t))
                for t in pending_tasks
            ]
            msg = (
                f"Isolation safety violation: {len(unresolved_names)} background task(s) "
                f"remain unresolved at isolation teardown: {unresolved_names}. "
                f"REFUSING to restore module-level database or broker references to prevent "
                f"active tasks from connecting to real external PostgreSQL or Redis services!"
            )
            _poison_environment(msg)
            if test_exc is None:
                raise RuntimeError(msg)
            else:
                raise RuntimeError(f"{msg} (Original test error: {test_exc})") from test_exc

        # Safe restoration path: execute rollback_stack in reverse order
        restoration_errors: List[Tuple[str, Exception]] = []
        for undo_action, desc in reversed(rollback_stack):
            _safe_restore(undo_action, desc, restoration_errors)

        if restoration_errors:
            error_details = "; ".join(f"{desc}: {err}" for desc, err in restoration_errors)
            _poison_environment(f"Teardown restoration failed: {error_details}")
            if test_exc is None:
                raise RuntimeError(f"Teardown restoration failed: {error_details}")
            else:
                raise RuntimeError(f"Teardown restoration failed ({error_details}) after test error: {test_exc}") from test_exc


@pytest.fixture(scope="function")
def db_session() -> Generator:
    """Create fresh database tables for each test function and fail safely if tasks remain unresolved."""
    _check_and_mark_poisoned()
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    test_exc: Any = None
    try:
        yield session
    except BaseException as exc:
        test_exc = exc
        raise
    finally:
        # Check _unresolved_tasks and tracked tasks BEFORE closing session or dropping tables
        with _registry_lock:
            pending_tasks = [t for t in _tracked_tasks if not t.done()]
            unresolved = list(_unresolved_tasks)

        if unresolved or pending_tasks:
            unresolved_names = unresolved + [
                getattr(getattr(t, "get_coro", lambda: None)(), "__name__", str(t))
                for t in pending_tasks
            ]
            msg = (
                f"Isolation safety violation: {len(unresolved_names)} background task(s) "
                f"could not be confirmed terminated before SQLite teardown: {unresolved_names}. "
                f"Preserving SQLite session and tables to prevent use-after-free or memory corruption."
            )
            _poison_environment(msg)
            if test_exc is None:
                raise RuntimeError(msg)
            else:
                raise RuntimeError(f"{msg} (Original test error: {test_exc})") from test_exc

        # Normal successful cleanup path: only close session and drop tables if ZERO tasks remain
        try:
            session.close()
        except Exception as sess_err:
            logger.warning(f"Error closing test database session: {sess_err}")

        try:
            Base.metadata.drop_all(bind=engine)
        except Exception as drop_err:
            logger.error(f"Error dropping SQLite test tables: {drop_err}", exc_info=True)
            _poison_environment(f"Failed dropping test tables: {drop_err}")
            if test_exc is None:
                raise RuntimeError(f"Failed dropping test tables: {drop_err}") from drop_err
            else:
                raise RuntimeError(f"Failed dropping test tables ({drop_err}) after test error: {test_exc}") from test_exc


@pytest.fixture(scope="function")
def client(db_session) -> Generator[TestClient, None, None]:
    """Test client fixture overriding get_db dependency with in-memory SQLite session.
    Cancels and awaits all RootGuard background tasks on the portal's event loop before client shutdown.
    """
    _check_and_mark_poisoned()

    original_lifespan = app.router.lifespan_context
    original_overrides = dict(app.dependency_overrides)

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db

    @asynccontextmanager
    async def _test_lifespan(app_instance):
        yield

    app.router.lifespan_context = _test_lifespan

    test_exc: Any = None
    portal_loop = None
    orig_loop_create_task = None

    try:
        with TestClient(app) as test_client:
            # 1. FAIL-CLOSED CHECK: verify portal exists and is active
            if not hasattr(test_client, "portal") or test_client.portal is None:
                msg = "TestClient portal is missing or inactive - cannot safely isolate background tasks."
                _poison_environment(msg)
                raise RuntimeError(msg)

            # 2. FAIL-CLOSED INSTRUMENTATION: hook portal loop create_task
            try:
                portal_loop = test_client.portal.call(asyncio.get_running_loop)
                orig_loop_create_task = portal_loop.create_task

                def _tracked_portal_create_task(coro, *args, **kwargs):
                    task = orig_loop_create_task(coro, *args, **kwargs)
                    coro_obj = getattr(task, "get_coro", lambda: None)()
                    coro_name = getattr(coro_obj, "__name__", "")
                    coro_code = getattr(coro_obj, "cr_code", None)
                    with _registry_lock:
                        is_tracked = (
                            coro_name in _ROOTGUARD_CORO_NAMES
                            or (coro_code is not None and coro_code in _ROOTGUARD_CODE_OBJECTS)
                        )
                    if is_tracked:
                        with _registry_lock:
                            _tracked_tasks.add(task)
                        task.add_done_callback(lambda t: _discard_task_safe(t))
                    return task

                def _discard_task_safe(t):
                    with _registry_lock:
                        _tracked_tasks.discard(t)

                portal_loop.create_task = _tracked_portal_create_task
            except Exception as loop_init_err:
                if portal_loop and orig_loop_create_task:
                    portal_loop.create_task = orig_loop_create_task
                msg = f"Failed to instrument TestClient portal event loop: {loop_init_err}"
                _poison_environment(msg)
                raise RuntimeError(msg) from loop_init_err

            # 3. YIELD TEST CLIENT ONLY AFTER SUCCESSFUL INSTRUMENTATION
            try:
                yield test_client
            except BaseException as exc:
                test_exc = exc
                raise
            finally:
                # --- AWAIT CANCELLATION ON OWNING EVENT LOOP WHILE PORTAL IS STILL ACTIVE ---
                if hasattr(test_client, "portal") and test_client.portal is not None:
                    async def _cancel_and_await_tracked_tasks() -> List[str]:
                        with _registry_lock:
                            pending = [t for t in _tracked_tasks if not t.done()]
                            tracked_codes = set(_ROOTGUARD_CODE_OBJECTS)

                        current_loop = asyncio.get_running_loop()
                        for t in asyncio.all_tasks(current_loop):
                            if t is not asyncio.current_task() and not t.done():
                                coro = getattr(t, "get_coro", lambda: None)()
                                coro_name = getattr(coro, "__name__", "")
                                coro_code = getattr(coro, "cr_code", None)
                                if (
                                    coro_name in _ROOTGUARD_CORO_NAMES
                                    or (coro_code is not None and coro_code in tracked_codes)
                                ):
                                    if t not in pending:
                                        pending.append(t)

                        if not pending:
                            return []

                        # Cancel each task directly on its owning event loop
                        for t in pending:
                            t.cancel()

                        # Await completion of all cancelled tasks on the event loop
                        done, not_done = await asyncio.wait(pending, timeout=3.0)
                        for t in done:
                            try:
                                t.exception()
                            except (asyncio.CancelledError, Exception):
                                pass

                        return [
                            getattr(getattr(t, "get_coro", lambda: None)(), "__name__", str(t))
                            for t in not_done
                        ]

                    try:
                        still_pending = test_client.portal.call(_cancel_and_await_tracked_tasks)
                        if still_pending:
                            with _registry_lock:
                                _unresolved_tasks.extend(still_pending)
                    except Exception as await_err:
                        logger.error(f"Error awaiting background tasks on portal loop: {await_err}", exc_info=True)
                        with _registry_lock:
                            _unresolved_tasks.append(f"PortalAwaitingError: {str(await_err)}")
                    finally:
                        if portal_loop and orig_loop_create_task:
                            portal_loop.create_task = orig_loop_create_task
                else:
                    with _registry_lock:
                        _unresolved_tasks.append("PortalMissingAtCleanup: TestClient portal was closed before task cancellation")
    finally:
        # Check unresolved tasks before deciding whether to restore dependency overrides
        with _registry_lock:
            pending_tasks = [t for t in _tracked_tasks if not t.done()]
            unresolved = list(_unresolved_tasks)

        if unresolved or pending_tasks:
            _poison_environment("Unresolved tasks detected during client teardown")
            logger.error("Preserving dependency overrides due to unresolved tasks during client teardown")
        else:
            # Restore lifespan and dependency overrides exception-safely
            restoration_errors: List[Tuple[str, Exception]] = []
            _safe_restore(lambda: setattr(app.router, "lifespan_context", original_lifespan), "app.router.lifespan_context", restoration_errors)
            _safe_restore(lambda: (app.dependency_overrides.clear(), app.dependency_overrides.update(original_overrides)), "app.dependency_overrides", restoration_errors)
            if restoration_errors:
                error_details = "; ".join(f"{desc}: {err}" for desc, err in restoration_errors)
                _poison_environment(f"Client teardown restoration failed: {error_details}")
                if test_exc is None:
                    raise RuntimeError(f"Client teardown restoration failed: {error_details}")
                else:
                    raise RuntimeError(f"Client teardown restoration failed ({error_details}) after test error: {test_exc}") from test_exc
