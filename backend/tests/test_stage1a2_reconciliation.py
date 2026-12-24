"""Stage 1A.2.3 regression tests for telemetry-driven verification and expired-window reconciliation."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import os
import threading
from types import SimpleNamespace
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.main as app_main
import app.workers.arq_worker as arq_worker
import app.workers.telemetry_worker as telemetry_worker
from app.core.config import settings
from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import Organization
from app.models.incident import IncidentRecord
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.remediation import RemediationExecutionRecord
from app.models.telemetry import TelemetryEvent, TelemetrySource
from app.models.telemetry_job import TelemetryJobRecord
from app.schemas.events import RootGuardEventType
from app.schemas.telemetry import TelemetryIngestRequest
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import DistributedEventBroker
from app.services.incident_generator import IncidentGeneratorService
from app.services.post_remediation_verifier import VerificationOutcome
from app.services.remediation_executor import RemediationExecutorService
from app.services.remediation_reconciliation import RemediationReconciliationService
from app.services.service_health_engine import ServiceHealthEngineService
from app.services.telemetry_service import TelemetryCollectorService


def _run(coro):
    return asyncio.run(coro)


def _spy_sse(monkeypatch):
    events = []
    lock = threading.Lock()

    async def _fake_publish(self, envelope):
        with lock:
            events.append((envelope.eventType, envelope.payload))
            return f"stream-{len(events)}"

    monkeypatch.setattr(DistributedEventBroker, "publish_event", _fake_publish)
    return events


def _seed_service_and_execution(
    db_session,
    *,
    svc_name: str = "payment-gateway",
    ver_started_at: datetime | None = None,
    ver_deadline_at: datetime | None = None,
    window_seconds: int = 120,
    status: str = "VERIFYING",
    health_status: str = "PENDING",
):
    org = Organization(name="Reconcile Org", slug=f"rec-org-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.flush()

    proj = Project(name="Core", organization_id=org.id)
    db_session.add(proj)
    db_session.flush()

    env = Environment(name="prod", project_id=proj.id)
    db_session.add(env)
    db_session.flush()

    flow = BusinessFlow(name="Checkout Flow", environment_id=env.id, is_active=True, sla_max_latency_ms=1000)
    db_session.add(flow)
    db_session.flush()

    svc = Service(name=svc_name, environment_id=env.id, health_status="DEGRADED")
    other_svc = Service(name=f"{svc_name}-billing", environment_id=env.id, health_status="HEALTHY")
    db_session.add_all([svc, other_svc])
    db_session.flush()

    src = TelemetrySource(organization_id=org.id, name="otlp-rec", source_type="OTLP", is_active=True)
    db_session.add(src)
    db_session.flush()

    now = datetime.now(timezone.utc)
    started = ver_started_at if ver_started_at is not None else (now - timedelta(seconds=10))
    deadline = (
        ver_deadline_at
        if ver_deadline_at is not None
        else (started + timedelta(seconds=window_seconds))
    )

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        service_id=svc.id,
        service_name=svc.name,
        title="Latency Degradation",
        severity="HIGH",
        status="VERIFYING" if status == "VERIFYING" else "EXECUTING_REMEDIATION",
        created_at=started - timedelta(minutes=2),
    )
    gov = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        service_name=svc.name,
        remediation_plan_id="PLAN-REC-1",
        action_title="Restart payment pool",
        status="APPROVED",
    )
    exec_rec = RemediationExecutionRecord(
        id=f"REM-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="PLAN-REC-1",
        governance_request_id=gov.id,
        status=status,
        health_verification_status=health_status if status == "VERIFYING" else None,
        current_step=1,
        total_steps=1,
        step_details=[{"step_number": 1, "name": "Scale Pool", "simulated_command": "echo ok"}],
        started_at=started - timedelta(seconds=5),
        verification_started_at=ver_started_at if ver_started_at is not None else started,
        verification_deadline_at=ver_deadline_at if ver_deadline_at is not None else deadline,
    )
    db_session.add_all([inc, gov, exec_rec])
    db_session.commit()

    return {
        "org": org,
        "proj": proj,
        "env": env,
        "flow": flow,
        "svc": svc,
        "other_svc": other_svc,
        "src": src,
        "inc": inc,
        "gov": gov,
        "exec": exec_rec,
    }


def _ingest_req(ctx, *, service_id=None, latency_ms=25.0, status_code=200, error_count=0, request_count=1):
    now = datetime.now(timezone.utc)
    return TelemetryIngestRequest(
        source_id=ctx["src"].id,
        organization_id=ctx["org"].id,
        service_id=service_id or ctx["svc"].id,
        business_flow_id=ctx["flow"].id,
        event_type="METRIC",
        metric_name="http_request_duration",
        latency_ms=latency_ms,
        status_code=status_code,
        error_count=error_count,
        request_count=request_count,
        trace_id=f"tr-{uuid.uuid4().hex[:10]}",
        span_id=f"sp-{uuid.uuid4().hex[:8]}",
        payload_json={"service_name": ctx["svc"].name},
        timestamp=now,
    )


def test_three_fresh_healthy_telemetry_events_auto_finalize_success_and_resolve(monkeypatch, db_session):
    ServiceHealthEngineService.clear_accumulators()
    IncidentGeneratorService.clear_cache()
    events = _spy_sse(monkeypatch)
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    ctx = _seed_service_and_execution(db_session)

    collector = TelemetryCollectorService(db_session)
    for idx in range(3):
        res = _run(collector.ingest(_ingest_req(ctx, latency_ms=25.0, status_code=200, error_count=0), ctx["org"].id))
        assert res.status == "ACCEPTED"
        db_session.refresh(ctx["exec"])
        db_session.refresh(ctx["inc"])
        if idx < 2:
            assert ctx["exec"].status == "VERIFYING"
            assert ctx["inc"].status == "VERIFYING"

    assert ctx["exec"].status == "SUCCESS"
    assert ctx["exec"].health_verification_status == "PASSED"
    assert ctx["exec"].health_score_post is not None and ctx["exec"].health_score_post >= 80.0
    assert ctx["inc"].status == "RESOLVED"

    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == ctx["inc"].id).all()
    assert [a.event_type for a in audits] == ["REMEDIATION_HEALTH_VERIFICATION_PASSED"]
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert [ev[0] for ev in events] == [
        RootGuardEventType.REMEDIATION_HEALTH_VERIFICATION_PASSED,
        RootGuardEventType.INCIDENT_STATUS_CHANGED,
    ]


def test_fresh_degraded_telemetry_auto_produces_verified_failure_and_simulated_rollback(monkeypatch, db_session):
    ServiceHealthEngineService.clear_accumulators()
    IncidentGeneratorService.clear_cache()
    events = _spy_sse(monkeypatch)
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    ctx = _seed_service_and_execution(db_session)

    collector = TelemetryCollectorService(db_session)
    for _ in range(3):
        res = _run(
            collector.ingest(
                _ingest_req(ctx, latency_ms=2200.0, status_code=503, error_count=10, request_count=20),
                ctx["org"].id,
            )
        )
        assert res.status == "ACCEPTED"

    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "FAILED_ROLLBACK"
    assert ctx["exec"].health_verification_status == "FAILED"
    assert "[SIMULATED ROLLBACK EXECUTED]" in (ctx["exec"].execution_logs or "")
    assert ctx["inc"].status == "ESCALATED_MANUAL_INTERVENTION"

    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == ctx["inc"].id).all()
    assert [a.event_type for a in audits] == ["REMEDIATION_HEALTH_VERIFICATION_FAILED"]
    assert any(ev[0] == RootGuardEventType.REMEDIATION_HEALTH_VERIFICATION_FAILED for ev in events)
    assert any(
        ev[0] == RootGuardEventType.INCIDENT_STATUS_CHANGED and ev[1].get("status") == "ESCALATED_MANUAL_INTERVENTION"
        for ev in events
    )


def test_insufficient_telemetry_and_expired_deadline_reconciles_unverified_without_rollback(monkeypatch, db_session):
    ServiceHealthEngineService.clear_accumulators()
    IncidentGeneratorService.clear_cache()
    events = _spy_sse(monkeypatch)
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)

    start_at = datetime.now(timezone.utc) - timedelta(seconds=180)
    deadline_at = start_at + timedelta(seconds=120)
    ctx = _seed_service_and_execution(db_session, ver_started_at=start_at, ver_deadline_at=deadline_at)

    # Single in-window healthy event (< min_samples=3)
    in_window_ts = start_at + timedelta(seconds=20)
    db_session.add(
        TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["src"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=20.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=in_window_ts,
            created_at=in_window_ts,
        )
    )
    db_session.commit()

    count = _run(RemediationReconciliationService().reconcile_expired_verifications(db_session))
    assert count == 1

    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "FAILED"
    assert ctx["exec"].health_verification_status == "UNVERIFIED"
    assert ctx["exec"].health_score_post is None
    assert "[SIMULATED ROLLBACK EXECUTED]" not in (ctx["exec"].execution_logs or "")
    assert "No rollback executed" in (ctx["exec"].execution_logs or "")
    assert ctx["inc"].status == "ESCALATED_MANUAL_INTERVENTION"
    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == ctx["inc"].id).all()
    assert [a.event_type for a in audits] == ["REMEDIATION_HEALTH_VERIFICATION_TIMED_OUT"]
    assert len(events) == 2


def test_late_reconciliation_accepts_valid_in_window_telemetry(monkeypatch, db_session):
    _spy_sse(monkeypatch)
    start_at = datetime.now(timezone.utc) - timedelta(seconds=300)
    deadline_at = start_at + timedelta(seconds=120)
    ctx = _seed_service_and_execution(db_session, ver_started_at=start_at, ver_deadline_at=deadline_at)

    # 3 valid healthy events collected BEFORE the original verification deadline
    for idx in range(3):
        ev_ts = start_at + timedelta(seconds=30 + idx)
        db_session.add(
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["src"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="latency",
                latency_ms=30.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=ev_ts,
                created_at=ev_ts,
            )
        )
    db_session.commit()

    count = _run(RemediationReconciliationService().reconcile_expired_verifications(db_session))
    assert count == 1

    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "SUCCESS"
    assert ctx["exec"].health_verification_status == "PASSED"
    assert ctx["inc"].status == "RESOLVED"


def test_legacy_null_deadline_handling_distinguishes_expired_active_and_missing_start(monkeypatch, db_session):
    _spy_sse(monkeypatch)
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(settings, "REMEDIATION_VERIFICATION_WINDOW_SECONDS", 120)

    # 1. Legacy NULL deadline + started 200s ago -> due via fallback window -> FAILED / UNVERIFIED
    expired_legacy = _seed_service_and_execution(db_session, ver_started_at=now - timedelta(seconds=200))
    expired_legacy["exec"].verification_deadline_at = None

    # 2. Legacy NULL deadline + started 30s ago -> still inside fallback window -> stays VERIFYING
    active_legacy = _seed_service_and_execution(db_session, ver_started_at=now - timedelta(seconds=30))
    active_legacy["exec"].verification_deadline_at = None

    # 3. NULL deadline + NULL verification_started_at -> never treated as immediately expired
    unstarted_legacy = _seed_service_and_execution(db_session, ver_started_at=now)
    unstarted_legacy["exec"].verification_started_at = None
    unstarted_legacy["exec"].verification_deadline_at = None

    db_session.commit()

    reconciled = _run(
        RemediationReconciliationService().reconcile_expired_verifications(db_session, evaluated_at=now)
    )
    assert reconciled == 1

    db_session.refresh(expired_legacy["exec"])
    db_session.refresh(active_legacy["exec"])
    db_session.refresh(unstarted_legacy["exec"])
    assert expired_legacy["exec"].status == "FAILED"
    assert expired_legacy["exec"].health_verification_status == "UNVERIFIED"
    assert active_legacy["exec"].status == "VERIFYING"
    assert unstarted_legacy["exec"].status == "VERIFYING"


def test_telemetry_ingestion_succeeds_when_verification_hook_raises(monkeypatch, db_session, caplog):
    ServiceHealthEngineService.clear_accumulators()
    IncidentGeneratorService.clear_cache()
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    ctx = _seed_service_and_execution(db_session)

    async def _boom(**_kwargs):
        raise RuntimeError("simulated verification hook failure")

    monkeypatch.setattr(
        RemediationReconciliationService,
        "reconcile_for_telemetry_event",
        staticmethod(_boom),
    )

    collector = TelemetryCollectorService(db_session)
    with caplog.at_level("WARNING"):
        res = _run(collector.ingest(_ingest_req(ctx, latency_ms=25.0, status_code=200), ctx["org"].id))

    assert res.status == "ACCEPTED"
    job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == res.event_id).first()
    assert job is not None
    assert job.status == "COMPLETED"
    assert "Post-telemetry remediation verification hook failed" in caplog.text


def test_workerless_mode_and_lifespan_shutdown_cleanup(monkeypatch, db_session):
    _spy_sse(monkeypatch)
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)

    start_at = datetime.now(timezone.utc) - timedelta(seconds=180)
    deadline_at = start_at + timedelta(seconds=120)
    ctx = _seed_service_and_execution(db_session, ver_started_at=start_at, ver_deadline_at=deadline_at)

    # Test periodic worker-less loop finalizes expired execution and stops cleanly
    SessionFactory = sessionmaker(bind=db_session.get_bind(), autocommit=False, autoflush=False)

    async def _exercise_loop():
        ev, task = app_main.start_workerless_remediation_reconciliation(
            SessionFactory, interval_seconds=0.02, batch_size=10
        )
        await asyncio.sleep(0.08)
        await app_main.stop_workerless_remediation_reconciliation(ev, task)
        assert task.done()
        assert not task.cancelled()

    _run(_exercise_loop())
    db_session.refresh(ctx["exec"])
    assert ctx["exec"].status == "FAILED"
    assert ctx["exec"].health_verification_status == "UNVERIFIED"

    # Also verify real FastAPI lifespan starts and cleans up task cleanly on worker-less shutdown,
    # and does NOT spawn duplicate task when ENABLE_ASYNC_WORKERS=true.
    observed_tasks = []
    orig_start = app_main.start_workerless_remediation_reconciliation

    def _spy_start(*args, **kwargs):
        ev, task = orig_start(*args, **kwargs)
        observed_tasks.append((ev, task))
        return ev, task

    monkeypatch.setattr(app_main, "validate_production_security", lambda _cfg: None)
    monkeypatch.setattr(app_main, "_ensure_database_migrations", lambda _e, _p: None)
    monkeypatch.setattr(app_main, "is_production_like_environment", lambda _env: True)
    monkeypatch.setattr(app_main, "ENABLE_PUBLIC_DEMO_ACCOUNT", False, raising=False)
    monkeypatch.setattr(settings, "ENABLE_PUBLIC_DEMO_ACCOUNT", False)
    monkeypatch.setattr(settings, "REMEDIATION_RECONCILIATION_INTERVAL_SECONDS", 60)
    monkeypatch.setattr(app_main, "start_workerless_remediation_reconciliation", _spy_start)

    async def _run_lifespan(async_workers: bool):
        monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", async_workers)
        async with app_main.lifespan(app_main.app):
            await asyncio.sleep(0)

    _run(_run_lifespan(False))
    assert len(observed_tasks) == 1
    assert observed_tasks[0][1].done()

    observed_tasks.clear()
    _run(_run_lifespan(True))
    assert observed_tasks == []


def test_arq_watchdog_invokes_bounded_reconciliation_and_async_worker_hook(monkeypatch, db_session):
    _spy_sse(monkeypatch)
    # 1. ARQ watchdog runs both telemetry reaper and bounded remediation reconciliation
    SessionFactory = sessionmaker(bind=db_session.get_bind(), autocommit=False, autoflush=False)
    watchdog_calls = []
    reconciler_calls = []

    monkeypatch.setattr(
        arq_worker,
        "get_job_watchdog",
        lambda: SimpleNamespace(reap_stuck_processing_jobs=lambda _db: watchdog_calls.append(True) or 0),
    )

    async def _fake_reconcile(_db):
        reconciler_calls.append(True)
        return 0

    monkeypatch.setattr(
        arq_worker,
        "get_remediation_reconciliation_service",
        lambda: SimpleNamespace(reconcile_expired_verifications=_fake_reconcile),
    )

    async def _run_once():
        shutdown = asyncio.Event()
        task = asyncio.create_task(arq_worker._watchdog_reaper_loop(SessionFactory, 60, shutdown))
        await asyncio.sleep(0.05)
        shutdown.set()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    _run(_run_once())
    assert len(watchdog_calls) >= 1
    assert len(reconciler_calls) >= 1

    # 2. Async telemetry worker (ARQ path: ENABLE_ASYNC_WORKERS=true) invokes verification hook after COMPLETED commit
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    ServiceHealthEngineService.clear_accumulators()
    IncidentGeneratorService.clear_cache()
    ctx = _seed_service_and_execution(db_session)

    for _ in range(3):
        now = datetime.now(timezone.utc)
        ev = TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["src"].id,
            service_id=ctx["svc"].id,
            business_flow_id=ctx["flow"].id,
            event_type="METRIC",
            metric_name="http_latency",
            latency_ms=30.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=now,
            created_at=now,
        )
        db_session.add(ev)
        db_session.flush()
        db_session.add(
            TelemetryJobRecord(
                event_id=ev.id,
                organization_id=ctx["org"].id,
                status="QUEUED",
                stage="HEALTH_CHECK",
            )
        )
        db_session.commit()
        ok = _run(
            telemetry_worker.process_telemetry_closed_loop(
                {}, str(ev.id), str(ctx["org"].id), db=db_session
            )
        )
        assert ok is True

    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "SUCCESS"
    assert ctx["inc"].status == "RESOLVED"


def test_cross_tenant_and_cross_service_telemetry_do_not_trigger_execution(monkeypatch, db_session):
    _spy_sse(monkeypatch)
    ServiceHealthEngineService.clear_accumulators()
    IncidentGeneratorService.clear_cache()
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)

    ctx_a = _seed_service_and_execution(db_session, svc_name="payment-gateway")
    ctx_b = _seed_service_and_execution(db_session, svc_name="payment-gateway", status="PENDING")

    seen_evaluations = []
    orig_eval = RemediationExecutorService.evaluate_and_finalize_verification

    async def _tracked_eval(self, db, execution_id, organization_id, evaluated_at=None):
        seen_evaluations.append((execution_id, organization_id))
        return await orig_eval(self, db=db, execution_id=execution_id, organization_id=organization_id, evaluated_at=evaluated_at)

    monkeypatch.setattr(RemediationExecutorService, "evaluate_and_finalize_verification", _tracked_eval)

    collector = TelemetryCollectorService(db_session)
    # 1. Cross-tenant: 3 healthy events for Org B with same service name
    for _ in range(3):
        _run(collector.ingest(_ingest_req(ctx_b, latency_ms=20.0), ctx_b["org"].id))

    # 2. Cross-service in same Org A: 3 healthy events for other_svc
    for _ in range(3):
        req_other = _ingest_req(ctx_a, service_id=ctx_a["other_svc"].id, latency_ms=20.0)
        req_other.payload_json = {"service_name": ctx_a["other_svc"].name}
        _run(collector.ingest(req_other, ctx_a["org"].id))

    db_session.refresh(ctx_a["exec"])
    assert ctx_a["exec"].status == "VERIFYING"
    assert ctx_a["exec"].health_verification_status == "PENDING"
    assert seen_evaluations == []


def test_reconciliation_is_bounded_and_isolates_per_execution_failures(monkeypatch, db_session):
    _spy_sse(monkeypatch)
    start_at = datetime.now(timezone.utc) - timedelta(seconds=300)
    ctxs = [
        _seed_service_and_execution(
            db_session,
            svc_name=f"svc-{i}",
            ver_started_at=start_at + timedelta(seconds=i),
            ver_deadline_at=start_at + timedelta(seconds=120 + i),
        )
        for i in range(6)
    ]

    # 1. Bounded batch size=2 leaves 4 VERIFYING
    finalized = _run(
        RemediationReconciliationService().reconcile_expired_verifications(db_session, batch_size=2)
    )
    assert finalized == 2
    remaining = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.status == "VERIFYING")
        .count()
    )
    assert remaining == 4

    # 2. Error on one execution does not block subsequent executions in the batch
    failing_id = ctxs[2]["exec"].id
    orig_eval = RemediationExecutorService.evaluate_and_finalize_verification

    async def _flaky_eval(self, db, execution_id, organization_id, evaluated_at=None):
        if execution_id == failing_id:
            raise RuntimeError("transient single-record failure")
        return await orig_eval(self, db=db, execution_id=execution_id, organization_id=organization_id, evaluated_at=evaluated_at)

    monkeypatch.setattr(RemediationExecutorService, "evaluate_and_finalize_verification", _flaky_eval)

    second_batch = _run(
        RemediationReconciliationService().reconcile_expired_verifications(db_session, batch_size=4)
    )
    assert second_batch == 3
    db_session.refresh(ctxs[2]["exec"])
    db_session.refresh(ctxs[3]["exec"])
    assert ctxs[2]["exec"].status == "VERIFYING"
    assert ctxs[3]["exec"].status == "FAILED"


def test_concurrent_telemetry_and_deadline_reconciliation_sqlite_sim(monkeypatch, db_session):
    events = _spy_sse(monkeypatch)
    start_at = datetime.now(timezone.utc) - timedelta(seconds=200)
    deadline_at = start_at + timedelta(seconds=120)
    ctx = _seed_service_and_execution(db_session, ver_started_at=start_at, ver_deadline_at=deadline_at)

    trigger_ev = None
    for idx in range(3):
        ev_ts = start_at + timedelta(seconds=30 + idx)
        ev = TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["src"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=25.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=ev_ts,
            created_at=ev_ts,
        )
        db_session.add(ev)
        trigger_ev = ev
    db_session.commit()

    SessionFactory = sessionmaker(bind=db_session.get_bind(), autocommit=False, autoflush=False)
    reconciler = RemediationReconciliationService()

    async def _race():
        s1 = SessionFactory()
        s2 = SessionFactory()
        try:
            ev1 = s1.query(TelemetryEvent).filter(TelemetryEvent.id == trigger_ev.id).first()
            return await asyncio.gather(
                reconciler.reconcile_for_telemetry_event(s1, ev1, ctx["org"].id),
                reconciler.reconcile_expired_verifications(s2),
            )
        finally:
            s1.close()
            s2.close()

    c1, c2 = _run(_race())
    assert c1 + c2 == 1
    assert sorted([c1, c2]) == [0, 1]
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "SUCCESS"
    assert ctx["inc"].status == "RESOLVED"
    dup_decision = _run(
        RemediationExecutorService().evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
        )
    )
    assert dup_decision.outcome == VerificationOutcome.VERIFIED_PASS
    assert dup_decision.finalized is False
    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == ctx["inc"].id).all()
    assert len(audits) == 1
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert len(events) == 2


def test_finalized_flag_and_reconciliation_count_prevent_duplicate_inflation(monkeypatch, db_session):
    """Winner returns finalized=True; pending, failed commits, duplicates, and losers return finalized=False."""
    events = _spy_sse(monkeypatch)
    start_at = datetime.now(timezone.utc) - timedelta(seconds=20)
    deadline_at = start_at + timedelta(seconds=120)
    ctx = _seed_service_and_execution(db_session, ver_started_at=start_at, ver_deadline_at=deadline_at)

    # Trigger telemetry event (only 1 sample -> UNVERIFIED_PENDING)
    ev1_ts = start_at + timedelta(seconds=5)
    ev1 = TelemetryEvent(
        organization_id=ctx["org"].id,
        source_id=ctx["src"].id,
        service_id=ctx["svc"].id,
        event_type="METRIC",
        metric_name="latency",
        latency_ms=25.0,
        status_code=200,
        error_count=0,
        request_count=1,
        payload_json={"service_name": ctx["svc"].name},
        timestamp=ev1_ts,
        created_at=ev1_ts,
    )
    db_session.add(ev1)
    db_session.commit()

    executor = RemediationExecutorService()
    reconciler = RemediationReconciliationService(executor_service=executor)

    # 1. Pending evaluation is not finalized and not counted by reconciliation
    pending_decision = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=10),
        )
    )
    assert pending_decision.outcome == VerificationOutcome.UNVERIFIED_PENDING
    assert pending_decision.finalized is False
    assert _run(reconciler.reconcile_for_telemetry_event(db_session, ev1, ctx["org"].id)) == 0
    assert (
        _run(
            reconciler.reconcile_expired_verifications(
                db_session,
                evaluated_at=start_at + timedelta(seconds=10),
            )
        )
        == 0
    )

    # Add remaining 2 healthy samples to reach min_samples=3
    latest_ev = None
    for idx in range(1, 3):
        ev_ts = start_at + timedelta(seconds=5 + idx)
        ev = TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["src"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=25.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=ev_ts,
            created_at=ev_ts,
        )
        db_session.add(ev)
        latest_ev = ev
    db_session.commit()

    # 2. Failed/rolled-back audit commit must not finalize or count
    def _failing_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    with monkeypatch.context() as mp:
        mp.setattr(AuditChainService, "create_audit_entry", staticmethod(_failing_audit))
        with pytest.raises(RuntimeError, match="simulated audit failure"):
            _run(
                executor.evaluate_and_finalize_verification(
                    db=db_session,
                    execution_id=ctx["exec"].id,
                    organization_id=ctx["org"].id,
                    evaluated_at=start_at + timedelta(seconds=30),
                )
            )
        assert _run(reconciler.reconcile_for_telemetry_event(db_session, latest_ev, ctx["org"].id)) == 0

    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "VERIFYING"
    assert ctx["inc"].status == "VERIFYING"
    assert db_session.query(GovernanceAuditLog).count() == 0
    assert events == []

    # 3. Winning invocation commits transition and returns finalized=True
    winning_decision = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=30),
        )
    )
    assert winning_decision.outcome == VerificationOutcome.VERIFIED_PASS
    assert winning_decision.finalized is True

    # 4. Subsequent duplicate invocation preserves outcome but returns finalized=False
    duplicate_decision = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=31),
        )
    )
    assert duplicate_decision.outcome == VerificationOutcome.VERIFIED_PASS
    assert duplicate_decision.finalized is False

    # 5. Reconciler receiving VERIFIED_PASS with finalized=False from a losing concurrent caller reports 0
    calls = []

    async def _simulated_losing_eval(db, execution_id, organization_id, evaluated_at=None):
        calls.append(execution_id)
        return replace(winning_decision, finalized=False, summary="skipped duplicate verification")

    stale_reconciler = RemediationReconciliationService(
        executor_service=SimpleNamespace(evaluate_and_finalize_verification=_simulated_losing_eval)
    )
    ctx_pending_row = _seed_service_and_execution(
        db_session,
        svc_name="payment-gateway",
        ver_started_at=start_at - timedelta(seconds=200),
        ver_deadline_at=start_at - timedelta(seconds=80),
    )
    pending_ev = TelemetryEvent(
        organization_id=ctx_pending_row["org"].id,
        source_id=ctx_pending_row["src"].id,
        service_id=ctx_pending_row["svc"].id,
        event_type="METRIC",
        metric_name="latency",
        latency_ms=25.0,
        status_code=200,
        error_count=0,
        request_count=1,
        payload_json={"service_name": ctx_pending_row["svc"].name},
        timestamp=start_at - timedelta(seconds=150),
        created_at=start_at - timedelta(seconds=150),
    )
    db_session.add(pending_ev)
    db_session.commit()

    loser_tel_count = _run(
        stale_reconciler.reconcile_for_telemetry_event(db_session, pending_ev, ctx_pending_row["org"].id)
    )
    loser_exp_count = _run(stale_reconciler.reconcile_expired_verifications(db_session))
    assert calls == [ctx_pending_row["exec"].id, ctx_pending_row["exec"].id]
    assert loser_tel_count == 0
    assert loser_exp_count == 0

    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == ctx["inc"].id).all()
    assert len(audits) == 1
    assert audits[0].event_type == "REMEDIATION_HEALTH_VERIFICATION_PASSED"
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert len(events) == 2


def test_remediation_get_endpoints_stay_read_only_and_settings_validate(monkeypatch, db_session):
    from app.api.v1 import remediation as remediation_api
    from app.core.config import Settings
    from app.models.identity import OrganizationMember, Role, User

    monkeypatch.delenv("REMEDIATION_RECONCILIATION_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("REMEDIATION_RECONCILIATION_BATCH_SIZE", raising=False)
    cfg = Settings(_env_file=None)
    assert cfg.REMEDIATION_RECONCILIATION_INTERVAL_SECONDS == 15
    assert cfg.REMEDIATION_RECONCILIATION_BATCH_SIZE == 25

    for invalid in ("0", "-1", "3601"):
        monkeypatch.setenv("REMEDIATION_RECONCILIATION_INTERVAL_SECONDS", invalid)
        with pytest.raises(ValueError):
            Settings(_env_file=None)
    monkeypatch.delenv("REMEDIATION_RECONCILIATION_INTERVAL_SECONDS", raising=False)

    for invalid in ("0", "-5", "501"):
        monkeypatch.setenv("REMEDIATION_RECONCILIATION_BATCH_SIZE", invalid)
        with pytest.raises(ValueError):
            Settings(_env_file=None)
    monkeypatch.delenv("REMEDIATION_RECONCILIATION_BATCH_SIZE", raising=False)

    start_at = datetime.now(timezone.utc) - timedelta(seconds=300)
    deadline_at = start_at + timedelta(seconds=120)
    ctx = _seed_service_and_execution(db_session, ver_started_at=start_at, ver_deadline_at=deadline_at)

    user = User(
        email=f"ro-viewer-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password="hash",
        full_name="Read Only Viewer",
        is_active=True,
    )
    role = Role(name="Viewer", code="viewer", organization_id=ctx["org"].id)
    db_session.add_all([user, role])
    db_session.flush()
    db_session.add(OrganizationMember(organization_id=ctx["org"].id, user_id=user.id, role_id=role.id))
    db_session.commit()
    db_session.refresh(user)

    listed = remediation_api.list_remediation_executions(current_user=user, db=db_session)
    detail = remediation_api.get_remediation_execution_by_id(
        execution_id=ctx["exec"].id, current_user=user, db=db_session
    )
    assert len(listed) == 1 and listed[0].status == "VERIFYING"
    assert detail.status == "VERIFYING"

    db_session.refresh(ctx["exec"])
    assert ctx["exec"].status == "VERIFYING"
    assert db_session.query(GovernanceAuditLog).count() == 0


def test_postgres_concurrent_telemetry_and_reaper_reconciliation(monkeypatch):
    """Real PostgreSQL concurrency test racing telemetry hook against deadline reaper on independent connections."""
    pg_url = os.environ.get("DATABASE_URL", "")
    require_pg = os.environ.get("REQUIRE_POSTGRES_CONCURRENCY_TESTS", "").strip().lower() in {
        "1",
        "true",
        "yes",
    } or os.environ.get("GITHUB_ACTIONS", "").strip().lower() == "true"

    if not pg_url.startswith("postgresql"):
        if require_pg:
            pytest.fail(
                "PostgreSQL concurrency validation is required in CI, but DATABASE_URL is not configured for PostgreSQL."
            )
        pytest.skip("PostgreSQL CI DATABASE_URL is not configured in this environment.")

    events = _spy_sse(monkeypatch)
    pg_engine = create_engine(pg_url, pool_size=5, max_overflow=5)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    start_at = datetime.now(timezone.utc) - timedelta(seconds=200)
    deadline_at = start_at + timedelta(seconds=120)
    setup_db = PgSession()
    org_id = inc_id = gov_id = exec_id = trigger_ev_id = None
    try:
        try:
            ctx = _seed_service_and_execution(setup_db, ver_started_at=start_at, ver_deadline_at=deadline_at)
            org_id = ctx["org"].id
            inc_id = ctx["inc"].id
            gov_id = ctx["gov"].id
            exec_id = ctx["exec"].id
            svc_name = ctx["svc"].name
            for idx in range(3):
                ev_ts = start_at + timedelta(seconds=30 + idx)
                ev = TelemetryEvent(
                    organization_id=org_id,
                    source_id=ctx["src"].id,
                    service_id=ctx["svc"].id,
                    event_type="METRIC",
                    metric_name="latency",
                    latency_ms=25.0,
                    status_code=200,
                    error_count=0,
                    request_count=1,
                    payload_json={"service_name": svc_name},
                    timestamp=ev_ts,
                    created_at=ev_ts,
                )
                setup_db.add(ev)
                setup_db.flush()
                trigger_ev_id = ev.id
            setup_db.commit()
        finally:
            setup_db.close()

        barrier = threading.Barrier(2)
        counts = []
        counts_lock = threading.Lock()
        errors = []

        def _run_telemetry_hook():
            sess = PgSession()
            try:
                ev = sess.query(TelemetryEvent).filter(TelemetryEvent.id == trigger_ev_id).first()
                barrier.wait(timeout=10)
                cnt = asyncio.run(
                    RemediationReconciliationService().reconcile_for_telemetry_event(sess, ev, org_id)
                )
                with counts_lock:
                    counts.append(cnt)
            except Exception as exc:
                with counts_lock:
                    errors.append(exc)
            finally:
                sess.close()

        def _run_reaper():
            sess = PgSession()
            try:
                barrier.wait(timeout=10)
                cnt = asyncio.run(
                    RemediationReconciliationService().reconcile_expired_verifications(sess)
                )
                with counts_lock:
                    counts.append(cnt)
            except Exception as exc:
                with counts_lock:
                    errors.append(exc)
            finally:
                sess.close()

        t1 = threading.Thread(target=_run_telemetry_hook)
        t2 = threading.Thread(target=_run_reaper)
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)

        assert not t1.is_alive() and not t2.is_alive()
        assert errors == []
        assert sum(counts) == 1
        assert sorted(counts) == [0, 1]

        verify_db = PgSession()
        try:
            final_exec = (
                verify_db.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == exec_id)
                .first()
            )
            final_inc = (
                verify_db.query(IncidentRecord)
                .filter(IncidentRecord.id == inc_id)
                .first()
            )
            audits = (
                verify_db.query(GovernanceAuditLog)
                .filter(GovernanceAuditLog.organization_id == org_id)
                .all()
            )
            dup_result = asyncio.run(
                RemediationExecutorService().evaluate_and_finalize_verification(
                    db=verify_db,
                    execution_id=exec_id,
                    organization_id=org_id,
                )
            )
            assert final_exec is not None and final_exec.status == "SUCCESS"
            assert final_exec.health_verification_status == "PASSED"
            assert final_inc is not None and final_inc.status == "RESOLVED"
            assert dup_result.outcome == VerificationOutcome.VERIFIED_PASS
            assert dup_result.finalized is False
            assert len(audits) == 1
            assert audits[0].event_type == "REMEDIATION_HEALTH_VERIFICATION_PASSED"
            assert AuditChainService.verify_organization_chain(verify_db, org_id).status == "VALID"
            assert len(events) == 2
        finally:
            verify_db.close()
    finally:
        cleanup_db = PgSession()
        try:
            if exec_id:
                cleanup_db.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.id == exec_id).delete()
            if gov_id:
                cleanup_db.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == gov_id).delete()
            if org_id:
                cleanup_db.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == org_id).delete()
            if inc_id:
                cleanup_db.query(IncidentRecord).filter(IncidentRecord.id == inc_id).delete()
            if org_id:
                cleanup_db.query(Organization).filter(Organization.id == org_id).delete()
            cleanup_db.commit()
        finally:
            cleanup_db.close()
            pg_engine.dispose()
