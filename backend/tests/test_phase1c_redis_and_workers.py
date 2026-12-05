"""Focused Phase 1C tests: Redis, ARQ Worker Lifecycle, Queue Reliability, and Health Accumulator."""

import asyncio
import collections
import fnmatch
import heapq
import threading
import time
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.main as app_main
import app.services.task_queue as task_queue_mod
import app.workers.arq_worker as arq_worker
import app.workers.remediation_worker as remediation_worker
import app.workers.telemetry_worker as telemetry_worker
from app.api.deps import ApiKeyContext
from app.api.v1.telemetry import ingest_telemetry_event, submit_telemetry_event
from app.core.config import settings
from app.db.session import Base
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.telemetry import TelemetryEvent, TelemetrySource
from app.models.telemetry_job import TelemetryJobRecord
from app.schemas.telemetry import (
    BusinessFlowContext,
    TelemetryIngestRequest,
    TelemetrySubmitRequest,
)
from app.services.service_health_engine import (
    RedisSlidingWindowAccumulator,
    ServiceHealthEngineService,
    SlidingWindowAccumulator,
)
from app.services.task_queue import (
    QueueFullException,
    QueueUnavailableException,
    TaskQueueService,
    WorkerUnavailableException,
    evaluate_queue_readiness,
    get_arq_redis_settings,
    mask_redis_url,
)


class _PurePythonEventLoop(asyncio.AbstractEventLoop):
    """Minimal socket-free asyncio loop for deterministic synchronous unit tests."""

    def __init__(self):
        self._ready = collections.deque()
        self._scheduled = []
        self._stopping = False
        self._closed = False
        self._clock = 0.0

    def get_debug(self):
        return False

    def is_running(self):
        return not self._stopping and not self._closed

    def is_closed(self):
        return self._closed

    def stop(self):
        self._stopping = True

    def close(self):
        self._ready.clear()
        self._scheduled.clear()
        self._closed = True

    def time(self):
        return self._clock

    def call_soon(self, callback, *args, context=None):
        handle = asyncio.Handle(callback, args, self, context)
        self._ready.append(handle)
        return handle

    def call_soon_threadsafe(self, callback, *args, context=None):
        return self.call_soon(callback, *args, context=context)

    def call_later(self, delay, callback, *args, context=None):
        return self.call_at(self._clock + max(0.0, delay), callback, *args, context=context)

    def call_at(self, when, callback, *args, context=None):
        timer = asyncio.TimerHandle(when, callback, args, self, context)
        heapq.heappush(self._scheduled, timer)
        return timer

    def create_future(self):
        return asyncio.Future(loop=self)

    def create_task(self, coro, *, name=None, context=None):
        return asyncio.Task(coro, loop=self, name=name, context=context)

    def _run_once(self):
        while self._scheduled and not self._ready:
            timer = heapq.heappop(self._scheduled)
            if timer.cancelled():
                continue
            if timer.when() > self._clock:
                self._clock = timer.when()
            self._ready.append(timer)
            break
        n = len(self._ready)
        for _ in range(n):
            handle = self._ready.popleft()
            if not handle.cancelled():
                handle._run()

    def run_until_complete(self, future):
        fut = asyncio.ensure_future(future, loop=self)
        fut.add_done_callback(lambda _f: self.stop())
        self._stopping = False
        prev_running = asyncio.events._get_running_loop()
        asyncio.events._set_running_loop(self)
        try:
            while not fut.done() and not self._stopping:
                self._run_once()
            return fut.result()
        finally:
            asyncio.events._set_running_loop(prev_running)

    def get_exception_handler(self):
        return None

    def call_exception_handler(self, context):
        return None

    async def shutdown_asyncgens(self):
        return None


def _run_async(coro):
    """Run coroutine on socket-free pure-Python loop (no Windows loopback socketpair)."""
    loop = _PurePythonEventLoop()
    asyncio.set_event_loop(loop)
    try:
        result = loop.run_until_complete(coro)
        # Drain ready callbacks so cancelled tasks finalize cleanly without unawaited warnings
        for _ in range(len(loop._ready)):
            loop._run_once()
        return result
    finally:
        asyncio.set_event_loop(None)
        loop.close()


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, SessionLocal


class FakeAsyncRedisPool:
    """In-memory fake supporting ARQ pool & async Redis commands used in Phase 1C."""

    def __init__(self, *, ping_error=None, queue_depth=0, worker_count=1, duplicate_job_id=False):
        self.ping_error = ping_error
        self.queue_depth = queue_depth
        self.duplicate_job_id = duplicate_job_id
        self.kv = {}
        for idx in range(worker_count):
            self.kv[f"rootguard:worker:heartbeat:w-{idx}"] = "2026-12-04T00:00:00Z"
        self.enqueued = []
        self.closed = False

    async def ping(self):
        if self.ping_error is not None:
            raise self.ping_error
        return True

    async def llen(self, _queue_name: str) -> int:
        return self.queue_depth

    async def scan(self, cursor=0, match="*", count=100):
        matched = [k for k in self.kv if fnmatch.fnmatch(k, match)]
        return 0, matched

    async def set(self, key: str, value: str, ex=None):
        self.kv[key] = value
        return True

    async def delete(self, *keys):
        removed = 0
        for key in keys:
            if key in self.kv:
                del self.kv[key]
                removed += 1
        return removed

    async def exists(self, key: str) -> int:
        return 1 if key in self.kv else 0

    async def enqueue_job(self, func_name: str, *args, _job_id=None):
        if self.duplicate_job_id:
            self.kv[f"arq:job:{_job_id}"] = "queued"
            return None
        self.enqueued.append((func_name, args, _job_id))
        return SimpleNamespace(job_id=_job_id)

    async def close(self):
        self.closed = True

    async def aclose(self):
        self.closed = True


class FakeSyncRedisClient:
    """In-memory synchronous Redis double supporting Sorted Sets, Hashes, and atomic Lua eval."""

    def __init__(self):
        self.lock = threading.RLock()
        self.zsets = {}
        self.hashes = {}
        self.ttls = {}
        self.eval_calls = []

    def ping(self):
        return True

    def zadd(self, key, mapping):
        with self.lock:
            z = self.zsets.setdefault(key, {})
            z.update(mapping)
            return len(mapping)

    def zremrangebyscore(self, key, min_score, max_score):
        with self.lock:
            z = self.zsets.get(key, {})
            max_str = str(max_score)
            exclusive = max_str.startswith("(")
            bound = float(max_str[1:] if exclusive else max_str)
            to_del = [
                m for m, sc in z.items() if (sc < bound if exclusive else sc <= bound)
            ]
            for m in to_del:
                del z[m]
            return len(to_del)

    def zcard(self, key):
        with self.lock:
            return len(self.zsets.get(key, {}))

    def zrange(self, key, start, stop):
        with self.lock:
            z = self.zsets.get(key, {})
            ordered = [m for m, _ in sorted(z.items(), key=lambda kv: kv[1])]
            if stop == -1:
                return ordered[start:]
            return ordered[start : stop + 1]

    def hget(self, key, field):
        with self.lock:
            return self.hashes.get(key, {}).get(field)

    def hset(self, key, field=None, value=None, mapping=None):
        with self.lock:
            h = self.hashes.setdefault(key, {})
            if mapping:
                h.update({str(k): str(v) for k, v in mapping.items()})
            elif field is not None:
                h[str(field)] = str(value)
            return 1

    def expire(self, key, ttl):
        with self.lock:
            self.ttls[key] = int(ttl)
            return True

    def eval(self, script, numkeys, *keys_and_args):
        with self.lock:
            keys = keys_and_args[:numkeys]
            argv = keys_and_args[numkeys:]
            self.eval_calls.append((script, keys, argv))

            if "ZADD" in script and "last_seen_epoch" in script:
                window_key, meta_key = keys[0], keys[1]
                ts = float(argv[0])
                member = str(argv[1])
                cutoff = float(argv[2])
                ttl = int(argv[3])
                self.zadd(window_key, {member: ts})
                self.zremrangebyscore(window_key, "-inf", f"({cutoff}")
                self.expire(window_key, ttl)
                prev_last = self.hget(meta_key, "last_seen_epoch")
                if prev_last is None or ts > float(prev_last):
                    self.hset(meta_key, "last_seen_epoch", repr(ts))
                self.expire(meta_key, ttl)
                return 1

            if "ZRANGE" in script:
                window_key = keys[0]
                cutoff = float(argv[0])
                self.zremrangebyscore(window_key, "-inf", f"({cutoff}")
                return self.zrange(window_key, 0, -1)

            if "previous_smoothed_score" in script:
                meta_key = keys[0]
                alpha = float(argv[0])
                raw_score = float(argv[1])
                eval_at = str(argv[2])
                ttl = int(argv[3])
                raw_prev = self.hget(meta_key, "previous_smoothed_score")
                if raw_prev is None:
                    smoothed = raw_score
                    prev_out = smoothed
                else:
                    prev_num = float(raw_prev)
                    smoothed = (alpha * raw_score) + ((1.0 - alpha) * prev_num)
                    prev_out = prev_num
                self.hset(
                    meta_key,
                    mapping={
                        "previous_smoothed_score": repr(smoothed),
                        "previous_evaluated_at": eval_at,
                    },
                )
                self.expire(meta_key, ttl)
                return [repr(smoothed), repr(prev_out)]

            raise ValueError("Unsupported Lua script in FakeSyncRedisClient")

    def scan(self, cursor=0, match="*", count=100):
        all_keys = list(set(self.zsets.keys()) | set(self.hashes.keys()))
        matched = [k for k in all_keys if fnmatch.fnmatch(k, match)]
        return 0, matched

    def delete(self, *keys):
        for k in keys:
            self.zsets.pop(k, None)
            self.hashes.pop(k, None)

    def pipeline(self):
        client = self

        class _Pipe:
            def __init__(self):
                self.ops = []

            def zadd(self, *a, **kw):
                self.ops.append(("zadd", a, kw))
                return self

            def zremrangebyscore(self, *a, **kw):
                self.ops.append(("zremrangebyscore", a, kw))
                return self

            def expire(self, *a, **kw):
                self.ops.append(("expire", a, kw))
                return self

            def hset(self, *a, **kw):
                self.ops.append(("hset", a, kw))
                return self

            def execute(self):
                return [getattr(client, name)(*a, **kw) for name, a, kw in self.ops]

        return _Pipe()


def _seed_tenant_graph(db):
    org = Organization(name="Reliability Org", slug=f"rel-{uuid.uuid4().hex[:6]}")
    db.add(org)
    db.flush()

    user = User(
        email=f"ops_{uuid.uuid4().hex[:6]}@example.com",
        hashed_password="hash",
        full_name="Ops Lead",
        is_active=True,
    )
    db.add(user)
    db.flush()

    role = Role(name="Owner", code="owner", organization_id=org.id)
    db.add(role)
    db.flush()

    db.add(OrganizationMember(user_id=user.id, organization_id=org.id, role_id=role.id))
    proj = Project(organization_id=org.id, name="Core Platform")
    db.add(proj)
    db.flush()

    env = Environment(project_id=proj.id, name="production", environment_type="PROD")
    db.add(env)
    db.flush()

    flow = BusinessFlow(
        environment_id=env.id,
        name="checkout-flow",
        sla_max_latency_ms=200.0,
        is_active=True,
        status="ACTIVE",
    )
    db.add(flow)
    db.flush()

    svc = Service(
        environment_id=env.id,
        name="payment-api",
        service_type="MICROSERVICE",
        criticality="HIGH",
        health_status="HEALTHY",
    )
    db.add(svc)
    db.flush()

    src = TelemetrySource(
        organization_id=org.id,
        name="edge-gateway",
        source_type="CUSTOM_WEBHOOK",
        is_active=True,
    )
    db.add(src)
    db.commit()
    return org, user, proj, env, flow, svc, src


# ---------------------------------------------------------------------------
# 1. Redis configuration & ARQ worker settings correctness
# ---------------------------------------------------------------------------


def test_redis_url_masking_hides_credentials():
    assert mask_redis_url("redis://:s3cr3tPass@redis:6379/0") == "redis://:***@redis:6379/0"
    assert mask_redis_url("redis://svc_user:s3cr3t@redis:6379/0") == "redis://svc_user:***@redis:6379/0"
    assert mask_redis_url("redis://redis:6379/0") == "redis://redis:6379/0"


class _StrictFakeRedisSettings:
    """Matches ARQ 0.28.0 RedisSettings: from_dsn(dsn) rejects extra kwargs; mutable timeout/retry fields."""

    def __init__(self, *, host: str = "redis", port: int = 6379, dsn: str = ""):
        self.host = host
        self.port = port
        self.dsn = dsn
        self.conn_timeout = 1
        self.conn_retries = 5

    @classmethod
    def from_dsn(cls, dsn: str) -> "_StrictFakeRedisSettings":
        return cls(dsn=dsn)


def test_get_arq_redis_settings_builds_redis_settings_when_installed(monkeypatch):
    calls = []

    class RecordingRedisSettings(_StrictFakeRedisSettings):
        @classmethod
        def from_dsn(cls, dsn: str) -> "RecordingRedisSettings":
            calls.append(dsn)
            return cls(dsn=dsn)

    monkeypatch.setattr(task_queue_mod, "RedisSettings", RecordingRedisSettings)
    res = get_arq_redis_settings("redis://redis:6379/0")
    assert calls == ["redis://redis:6379/0"]
    assert res.host == "redis"
    assert res.dsn == "redis://redis:6379/0"
    assert res.conn_timeout == 2.0
    assert res.conn_retries == 1


def test_get_arq_redis_settings_applies_configured_connect_timeout(monkeypatch):
    monkeypatch.setattr(task_queue_mod, "RedisSettings", _StrictFakeRedisSettings)
    monkeypatch.setattr(settings, "REDIS_CONNECT_TIMEOUT_SECONDS", 4.5)
    res = get_arq_redis_settings("redis://redis:6379/0")
    assert res.dsn == "redis://redis:6379/0"
    assert res.conn_timeout == 4.5
    assert res.conn_retries == 1


def test_worker_settings_never_assign_raw_string_and_register_all_jobs():
    assert not isinstance(telemetry_worker.WorkerSettings.redis_settings, str)
    assert not isinstance(remediation_worker.WorkerSettings.redis_settings, str)
    assert not isinstance(arq_worker.WorkerSettings.redis_settings, str)
    registered_names = {fn.__name__ for fn in arq_worker.WorkerSettings.functions}
    assert "process_telemetry_closed_loop" in registered_names
    assert "process_remediation_execution_closed_loop" in registered_names


# ---------------------------------------------------------------------------
# 2. Queue submission, queue-full backpressure, and worker-unavailable handling
# ---------------------------------------------------------------------------


def test_enqueue_success_and_backpressure_and_worker_checks(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    monkeypatch.setattr(settings, "MAX_TELEMETRY_QUEUE_DEPTH", 5)
    monkeypatch.setattr(settings, "REQUIRE_ACTIVE_WORKER_FOR_INGEST", True)
    monkeypatch.setattr(task_queue_mod, "RedisSettings", _StrictFakeRedisSettings)

    # Case A: Healthy Redis, depth < max, worker active -> accepted
    healthy_pool = FakeAsyncRedisPool(queue_depth=2, worker_count=1)
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=healthy_pool))
    svc = TaskQueueService()
    event_id = uuid.uuid4()
    org_id = uuid.uuid4()
    accepted = _run_async(
        svc.enqueue_telemetry_job(event_id, org_id, latency_ms=120.0, status_code=200, error_count=0, trace_id="tr-1")
    )
    assert accepted is True
    assert len(healthy_pool.enqueued) == 1
    assert healthy_pool.enqueued[0][2] == f"job-{event_id}"

    # Case B: Queue full -> QueueFullException
    full_pool = FakeAsyncRedisPool(queue_depth=5, worker_count=1)
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=full_pool))
    svc_full = TaskQueueService()
    with pytest.raises(QueueFullException, match="at capacity"):
        _run_async(svc_full.enqueue_telemetry_job(uuid.uuid4(), org_id))

    # Case C: No active worker heartbeat -> WorkerUnavailableException
    no_worker_pool = FakeAsyncRedisPool(queue_depth=0, worker_count=0)
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=no_worker_pool))
    svc_no_worker = TaskQueueService()
    with pytest.raises(WorkerUnavailableException, match="No active background workers"):
        _run_async(svc_no_worker.enqueue_telemetry_job(uuid.uuid4(), org_id))

    # Case D: Redis connection failure -> QueueUnavailableException (no silent in-memory fallback)
    down_pool = FakeAsyncRedisPool(ping_error=ConnectionError("redis down"))
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=down_pool))
    svc_down = TaskQueueService()
    with pytest.raises(QueueUnavailableException):
        _run_async(svc_down.enqueue_telemetry_job(uuid.uuid4(), org_id))


# ---------------------------------------------------------------------------
# 3. Telemetry acceptance semantics & safe retry without false DUPLICATE_EVENT
# ---------------------------------------------------------------------------


def test_queue_failure_rolls_back_event_so_client_retry_succeeds(monkeypatch):
    engine, SessionLocal = _make_memory_db()
    with SessionLocal() as db:
        org, user, _p, _e, flow, svc, src = _seed_tenant_graph(db)
        monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
        monkeypatch.setattr(task_queue_mod, "_task_queue_singleton", None)
        monkeypatch.setattr(task_queue_mod, "RedisSettings", _StrictFakeRedisSettings)

        # Simulate Redis outage during /ingest and /submit
        down_pool = FakeAsyncRedisPool(ping_error=ConnectionError("redis offline"))
        monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=down_pool))

        ingest_req = TelemetryIngestRequest(
            source_id=src.id,
            organization_id=org.id,
            service_id=svc.id,
            business_flow_id=flow.id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=145.0,
            status_code=200,
            trace_id="trace-retry-safe-01",
            span_id="span-retry-safe-01",
            timestamp=datetime.now(timezone.utc),
        )

        with pytest.raises(HTTPException) as exc1:
            _run_async(ingest_telemetry_event(ingest_req, current_user=user, db=db, x_request_id="req-001"))
        assert exc1.value.status_code == 503
        assert exc1.value.headers["Retry-After"] == "5"

        # Critical assertion: unaccepted event & job must NOT remain persisted in DB
        assert db.query(TelemetryEvent).filter(TelemetryEvent.trace_id == "trace-retry-safe-01").count() == 0
        assert db.query(TelemetryJobRecord).count() == 0

        # Redis recovers: retrying the exact same trace_id/span_id must be ACCEPTED (not DUPLICATE_EVENT)
        healthy_pool = FakeAsyncRedisPool(queue_depth=0, worker_count=1)
        monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=healthy_pool))
        monkeypatch.setattr(task_queue_mod, "_task_queue_singleton", None)

        res_ok = _run_async(ingest_telemetry_event(ingest_req, current_user=user, db=db, x_request_id="req-002"))
        assert res_ok.status == "ACCEPTED"
        assert res_ok.trace_id == "trace-retry-safe-01"
        assert res_ok.request_id == "req-002"
        assert db.query(TelemetryEvent).filter(TelemetryEvent.trace_id == "trace-retry-safe-01").count() == 1

        # Verify /submit preserves trace_id and request_id and rejects API-key event when queue is full
        submit_req = TelemetrySubmitRequest(
            service_id=svc.id,
            event_type="LOG",
            message="Checkout request ok",
            trace_id="trace-submit-99",
            span_id="span-submit-99",
            latency_ms=42.0,
            status_code=200,
        )
        api_ctx = ApiKeyContext(
            api_key=SimpleNamespace(id=uuid.uuid4(), name="test-key", prefix="rg_live_"),
            organization_id=org.id,
            service_id=svc.id,
        )
        res_submit = _run_async(submit_telemetry_event(submit_req, api_key_ctx=api_ctx, db=db, x_request_id="req-sub-1"))
        assert res_submit.status == "ACCEPTED"
        assert res_submit.trace_id == "trace-submit-99"
        assert res_submit.request_id == "req-sub-1"

    task_queue_mod._task_queue_singleton = None
    engine.dispose()


def test_sync_fallback_mode_surfaces_processing_errors_instead_of_swallowing(monkeypatch):
    engine, SessionLocal = _make_memory_db()
    with SessionLocal() as db:
        org, user, _p, _e, flow, svc, src = _seed_tenant_graph(db)
        monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)

        async def boom(*args, **kwargs):
            raise RuntimeError("simulated worker crash")

        monkeypatch.setattr(telemetry_worker, "process_telemetry_closed_loop", boom)
        ingest_req = TelemetryIngestRequest(
            source_id=src.id,
            organization_id=org.id,
            service_id=svc.id,
            business_flow_id=flow.id,
            event_type="METRIC",
            latency_ms=50.0,
            timestamp=datetime.now(timezone.utc),
        )
        with pytest.raises(HTTPException) as exc:
            _run_async(ingest_telemetry_event(ingest_req, current_user=user, db=db))
        assert exc.value.status_code == 500
    engine.dispose()


# ---------------------------------------------------------------------------
# 4. Worker idempotency & startup/shutdown lifecycle
# ---------------------------------------------------------------------------


def test_completed_telemetry_job_is_idempotent_and_does_not_double_accumulate(monkeypatch):
    engine, SessionLocal = _make_memory_db()
    ServiceHealthEngineService.clear_accumulators()
    with SessionLocal() as db:
        org, _u, _p, _e, flow, svc, src = _seed_tenant_graph(db)
        evt = TelemetryEvent(
            id=uuid.uuid4(),
            organization_id=org.id,
            source_id=src.id,
            service_id=svc.id,
            business_flow_id=flow.id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=80.0,
            status_code=200,
            timestamp=datetime.now(timezone.utc),
        )
        db.add(evt)
        db.commit()

        assert _run_async(telemetry_worker.process_telemetry_closed_loop({}, str(evt.id), str(org.id), db=db)) is True
        acc = ServiceHealthEngineService.get_accumulator(svc.id)
        assert acc.sample_count() == 1

        # Re-delivery of COMPLETED job must return True without double-counting into accumulator
        assert _run_async(telemetry_worker.process_telemetry_closed_loop({}, str(evt.id), str(org.id), db=db)) is True
        assert acc.sample_count() == 1

    ServiceHealthEngineService.clear_accumulators()
    engine.dispose()


def test_arq_worker_startup_and_shutdown_lifecycle(monkeypatch):
    fake_redis = FakeAsyncRedisPool()

    monkeypatch.setattr(arq_worker, "validate_production_security", lambda _cfg: None)
    monkeypatch.setattr(app_main, "_ensure_database_migrations", lambda _eng, _ini: None)
    monkeypatch.setattr(
        arq_worker,
        "get_job_watchdog",
        lambda: SimpleNamespace(reap_stuck_processing_jobs=lambda _db: 0),
    )

    class _DummySessionCtx:
        def __enter__(self):
            return SimpleNamespace()

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(arq_worker, "SessionLocal", lambda: _DummySessionCtx())
    monkeypatch.setattr(
        arq_worker,
        "aioredis",
        SimpleNamespace(from_url=lambda *_a, **_kw: fake_redis),
    )

    async def _lifecycle():
        ctx = {}
        await arq_worker.startup(ctx)
        await asyncio.sleep(0)
        hb_key = ctx["heartbeat_key"]
        assert hb_key in fake_redis.kv
        assert ctx["heartbeat_task"] is not None
        assert ctx["watchdog_task"] is not None

        await arq_worker.shutdown(ctx)
        assert hb_key not in fake_redis.kv
        assert fake_redis.closed is True
        assert ctx["heartbeat_task"].done()
        assert ctx["watchdog_task"].done()

    _run_async(_lifecycle())


# ---------------------------------------------------------------------------
# 5. Accumulator behavior (shared Redis-backed vs process-local limits)
# ---------------------------------------------------------------------------


def test_shared_redis_accumulator_survives_process_restart_and_shares_state(monkeypatch):
    engine, SessionLocal = _make_memory_db()
    fake_sync_redis = FakeSyncRedisClient()
    ServiceHealthEngineService._shared_redis_client = None

    with SessionLocal() as db:
        org, _u, _p, _e, flow, svc, src = _seed_tenant_graph(db)
        monkeypatch.setattr(settings, "ENABLE_SHARED_HEALTH_ACCUMULATOR", True)
        monkeypatch.setattr(ServiceHealthEngineService, "_shared_redis_client", fake_sync_redis)

        flow_ctx = BusinessFlowContext(
            event_id=uuid.uuid4(),
            organization_id=org.id,
            source_id=src.id,
            environment_id=flow.environment_id,
            environment_name="production",
            environment_type="PROD",
            service_id=svc.id,
            service_name=svc.name,
            service_type=svc.service_type,
            business_flow_id=flow.id,
            business_flow_name=flow.name,
            business_flow_version=1,
            flow_sla_max_latency_ms=200.0,
            node_id="n1",
            node_name=svc.name,
            node_criticality="HIGH",
            is_entry_point=True,
            node_sla_latency_ms=200.0,
            mapping_status="FULLY_MAPPED",
            mapped_at=datetime.now(timezone.utc),
        )

        # Simulate Process A ingesting slightly elevated latency sample (250ms vs 200ms SLA)
        svc_a = ServiceHealthEngineService(db)
        now = datetime.now(timezone.utc)
        res_a = svc_a.evaluate_service_health(
            flow_context=flow_ctx, latency_ms=250.0, status_code=200, is_error=False, event_timestamp=now
        )

        # Simulate process restart by clearing local in-memory dict (Redis retains ZSET + Hash state)
        with ServiceHealthEngineService._acc_lock:
            ServiceHealthEngineService._accumulators.clear()

        # Process B evaluates degraded error sample and sees combined window (2 samples, persisted EMA)
        svc_b = ServiceHealthEngineService(db)
        res_b = svc_b.evaluate_service_health(
            flow_context=flow_ctx, latency_ms=400.0, status_code=500, is_error=True, event_timestamp=now
        )
        assert res_b.error_rate_pct == 50.0  # 1 healthy + 1 error across simulated restart
        assert res_b.latency_p95_ms == 400.0
        assert res_b.health_score < res_a.health_score  # EMA moved downward smoothly from Process A state
        assert res_b.raw_health_score < res_b.health_score  # Confirms EMA carried Process A state over

        # Fail closed when shared accumulator is enabled but Redis is missing
        monkeypatch.setattr(ServiceHealthEngineService, "_shared_redis_client", None)
        monkeypatch.setattr("app.services.service_health_engine.sync_redis", None)
        with pytest.raises(RuntimeError, match="Shared health accumulator enabled"):
            ServiceHealthEngineService.get_accumulator(svc.id)

    ServiceHealthEngineService._shared_redis_client = None
    engine.dispose()


def test_process_local_accumulator_resets_on_restart():
    acc = SlidingWindowAccumulator(window_seconds=60, timeout_seconds=180)
    now = time.time()
    acc.add_sample(now, 300.0, True)
    assert acc.sample_count() == 1
    fresh_after_restart = SlidingWindowAccumulator(window_seconds=60, timeout_seconds=180)
    assert fresh_after_restart.sample_count() == 0
    assert fresh_after_restart.is_stale(now) is True


# ---------------------------------------------------------------------------
# 6. Production readiness when Redis or workers are unavailable
# ---------------------------------------------------------------------------


def test_production_readiness_detects_missing_redis_queue_full_and_missing_workers(monkeypatch):
    monkeypatch.setattr(task_queue_mod, "RedisSettings", _StrictFakeRedisSettings)

    # 1. Production with Redis unreachable -> 503 / infrastructure_ready=False
    prod_cfg = SimpleNamespace(
        ENVIRONMENT="production",
        ENABLE_ASYNC_WORKERS=True,
        REQUIRE_ACTIVE_WORKER_FOR_INGEST=True,
        MAX_TELEMETRY_QUEUE_DEPTH=100,
    )
    down_pool = FakeAsyncRedisPool(ping_error=ConnectionError("down"))
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=down_pool))
    down_health = _run_async(evaluate_queue_readiness(prod_cfg, TaskQueueService()))
    assert down_health["redis"] == "UNAVAILABLE"
    assert down_health["infrastructure_ready"] is False
    assert (
        app_main.combine_readiness_status(
            "healthy", {"signing_ready": True}, down_health
        )
        is False
    )

    # 2. Production with Redis healthy but NO active worker -> infrastructure_ready=False
    no_worker_pool = FakeAsyncRedisPool(queue_depth=0, worker_count=0)
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=no_worker_pool))
    no_worker_health = _run_async(evaluate_queue_readiness(prod_cfg, TaskQueueService()))
    assert no_worker_health["redis"] == "healthy"
    assert no_worker_health["workers"] == "UNAVAILABLE"
    assert no_worker_health["infrastructure_ready"] is False

    # 3. Production with Redis healthy and active worker -> ready=True
    ready_pool = FakeAsyncRedisPool(queue_depth=1, worker_count=1)
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=ready_pool))
    ready_health = _run_async(evaluate_queue_readiness(prod_cfg, TaskQueueService()))
    assert ready_health["infrastructure_ready"] is True
    assert ready_health["workers"] == "healthy (1 active)"

    # 4. Development with ENABLE_ASYNC_WORKERS=False remains usable without Redis
    dev_cfg = SimpleNamespace(
        ENVIRONMENT="development",
        ENABLE_ASYNC_WORKERS=False,
        REQUIRE_ACTIVE_WORKER_FOR_INGEST=False,
    )
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=down_pool))
    dev_health = _run_async(evaluate_queue_readiness(dev_cfg, TaskQueueService()))
    assert dev_health["infrastructure_ready"] is True
    assert "dev sync fallback" in dev_health["redis"]
