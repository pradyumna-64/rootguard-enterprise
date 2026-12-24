"""Stage 0.3 focused tests: Render PostgreSQL URL normalization, explicit production sync mode,
remediation independent session lifecycle, governance/audit enforcement, and ARQ async preservation.
"""

import asyncio
import json
from types import SimpleNamespace
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

import app.api.v1.governance as governance_api
import app.api.v1.remediation as remediation_api
import app.main as app_main
import app.services.task_queue as task_queue_mod
import app.workers.remediation_worker as remediation_worker_mod
from app.core.config import Settings, normalize_database_url
from app.models.governance import GovernanceApprovalRequest
from app.models.identity import Organization, User
from app.models.incident import IncidentRecord
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.remediation import RemediationExecutionRecord
from app.models.telemetry import TelemetrySource
from app.models.telemetry_job import TelemetryJobRecord
from app.schemas.governance import GovernanceDecisionRequest
from app.schemas.remediation import RemediationRetryRequest
from app.schemas.telemetry import TelemetryIngestRequest
from app.services.audit_chain import AuditChainService
from app.services.task_queue import TaskQueueService, evaluate_queue_readiness
from app.services.telemetry_service import TelemetryCollectorService
from tests.test_phase1c_redis_and_workers import (
    FakeAsyncRedisPool,
    _StrictFakeRedisSettings,
    _run_async,
)


STRONG_JWT = "prod-jwt-signing-key-9X#mK2$pLqR7vT4wZ8nB1cF6hJ3!"
STRONG_HMAC = "prod-hmac-audit-key-5V@dP8!nM3qW6xY9zA2sC4eR7tU!"


# ---------------------------------------------------------------------------
# 1. Render PostgreSQL URL Normalization & Alembic Compatibility
# ---------------------------------------------------------------------------


def test_normalize_database_url_rewrites_postgres_scheme_preserving_params_and_alembic_percent():
    render_url = (
        "postgres://rg_user:Str0ng%25Pass2026!@dpg-abc123-a.oregon-postgres.render.com:5432/"
        "rootguard_demo?sslmode=require&connect_timeout=10"
    )
    normalized = normalize_database_url(render_url)
    assert normalized is not None
    assert normalized.startswith("postgresql+psycopg2://")
    assert "rg_user:Str0ng%25Pass2026!@dpg-abc123-a.oregon-postgres.render.com:5432/rootguard_demo" in normalized
    assert "sslmode=require" in normalized
    assert "connect_timeout=10" in normalized

    parsed = make_url(normalized)
    assert parsed.drivername == "postgresql+psycopg2"
    assert parsed.username == "rg_user"
    assert parsed.password == "Str0ng%Pass2026!"
    assert parsed.query["sslmode"] == "require"

    cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        SECRET_KEY=STRONG_JWT,
        GOVERNANCE_HMAC_SECRET=STRONG_HMAC,
        DATABASE_URL=render_url,
    )
    assert cfg.DATABASE_URL == normalized
    assert "%25" in cfg.DATABASE_URL
    assert "%%25" in cfg.get_alembic_database_url()

    # Standard postgresql:// and sqlite:// remain intact
    assert normalize_database_url("sqlite:///:memory:") == "sqlite:///:memory:"
    assert (
        normalize_database_url("postgresql://u:StrongPass1234@db:5432/app")
        == "postgresql://u:StrongPass1234@db:5432/app"
    )


def test_normalize_database_url_still_rejects_weak_password_in_postgres_scheme_without_leaking():
    sentinel_weak = "WeakRender9"
    weak_render_url = f"postgres://rg_user:{sentinel_weak}@dpg-xyz-a/rootguard"
    with pytest.raises(ValueError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=STRONG_JWT,
            GOVERNANCE_HMAC_SECRET=STRONG_HMAC,
            DATABASE_URL=weak_render_url,
        )
    assert "DATABASE_URL" in str(exc_info.value)
    assert sentinel_weak not in str(exc_info.value)
    assert sentinel_weak not in repr(exc_info.value.errors())


# ---------------------------------------------------------------------------
# 2 & 3. Production Readiness: Explicit Sync Mode vs Async Mode Without Redis
# ---------------------------------------------------------------------------


def test_production_readiness_recognizes_explicit_sync_mode_without_false_redis_or_worker_health(
    monkeypatch, db_session
):
    monkeypatch.setattr(settings_ref := app_main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings_ref, "SECRET_KEY", STRONG_JWT)
    monkeypatch.setattr(settings_ref, "GOVERNANCE_HMAC_SECRET", STRONG_HMAC)
    monkeypatch.setattr(settings_ref, "ENABLE_ASYNC_WORKERS", False)
    monkeypatch.setattr(settings_ref, "REQUIRE_ACTIVE_WORKER_FOR_INGEST", False)
    monkeypatch.setattr(task_queue_mod, "RedisSettings", _StrictFakeRedisSettings)
    down_pool = FakeAsyncRedisPool(ping_error=ConnectionError("no redis on render free"))
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=down_pool))
    monkeypatch.setattr(task_queue_mod, "_task_queue_singleton", None)

    resp = _run_async(app_main.enterprise_readiness_check(db=db_session))
    assert resp.status_code == 200
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["status"] == "ready"
    assert payload["database"] == "healthy"
    assert payload["redis"] == "unavailable (sync mode)"
    assert payload["queue"] == "sync (single-instance)"
    assert payload["workers"] == "disabled (sync mode)"

    # Contradictory config (worker required while async disabled) must NOT silently pass
    contradictory_cfg = SimpleNamespace(
        ENVIRONMENT="production",
        ENABLE_ASYNC_WORKERS=False,
        REQUIRE_ACTIVE_WORKER_FOR_INGEST=True,
        MAX_TELEMETRY_QUEUE_DEPTH=100,
    )
    contradictory = _run_async(evaluate_queue_readiness(contradictory_cfg, TaskQueueService()))
    assert contradictory["infrastructure_ready"] is False
    assert contradictory["redis"] == "UNAVAILABLE"


def test_production_readiness_fails_503_when_async_enabled_and_redis_missing(monkeypatch, db_session):
    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(app_main.settings, "SECRET_KEY", STRONG_JWT)
    monkeypatch.setattr(app_main.settings, "GOVERNANCE_HMAC_SECRET", STRONG_HMAC)
    monkeypatch.setattr(app_main.settings, "ENABLE_ASYNC_WORKERS", True)
    monkeypatch.setattr(app_main.settings, "REQUIRE_ACTIVE_WORKER_FOR_INGEST", True)
    monkeypatch.setattr(task_queue_mod, "RedisSettings", _StrictFakeRedisSettings)
    down_pool = FakeAsyncRedisPool(ping_error=ConnectionError("redis missing"))
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=down_pool))
    monkeypatch.setattr(task_queue_mod, "_task_queue_singleton", None)

    resp = _run_async(app_main.enterprise_readiness_check(db=db_session))
    assert resp.status_code == 503
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["status"] == "unhealthy"
    assert payload["redis"] == "UNAVAILABLE"
    assert payload["workers"] == "UNAVAILABLE"


def _configure_readiness_env(monkeypatch, *, async_enabled: bool, require_worker: bool, pool):
    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(app_main.settings, "SECRET_KEY", STRONG_JWT)
    monkeypatch.setattr(app_main.settings, "GOVERNANCE_HMAC_SECRET", STRONG_HMAC)
    monkeypatch.setattr(app_main.settings, "ENABLE_ASYNC_WORKERS", async_enabled)
    monkeypatch.setattr(app_main.settings, "REQUIRE_ACTIVE_WORKER_FOR_INGEST", require_worker)
    monkeypatch.setattr(task_queue_mod, "RedisSettings", _StrictFakeRedisSettings)
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=pool))
    monkeypatch.setattr(task_queue_mod, "_task_queue_singleton", None)


def test_readiness_sync_mode_both_flags_false_redis_unavailable(monkeypatch, db_session):
    down_pool = FakeAsyncRedisPool(ping_error=ConnectionError("redis down"))
    _configure_readiness_env(monkeypatch, async_enabled=False, require_worker=False, pool=down_pool)

    resp = _run_async(app_main.enterprise_readiness_check(db=db_session))
    assert resp.status_code == 200
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["status"] == "ready"
    assert payload["redis"] == "unavailable (sync mode)"
    assert payload["queue"] == "sync (single-instance)"
    assert payload["workers"] == "disabled (sync mode)"


def test_readiness_sync_mode_both_flags_false_redis_available(monkeypatch, db_session):
    up_pool = FakeAsyncRedisPool(queue_depth=0, worker_count=0)
    _configure_readiness_env(monkeypatch, async_enabled=False, require_worker=False, pool=up_pool)

    resp = _run_async(app_main.enterprise_readiness_check(db=db_session))
    assert resp.status_code == 200
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["status"] == "ready"
    assert payload["redis"] == "healthy"
    assert payload["queue"] == "sync (single-instance)"
    assert payload["workers"] == "disabled (sync mode)"


def test_readiness_async_enabled_redis_unavailable_fails(monkeypatch, db_session):
    down_pool = FakeAsyncRedisPool(ping_error=ConnectionError("redis down"))
    _configure_readiness_env(monkeypatch, async_enabled=True, require_worker=True, pool=down_pool)

    resp = _run_async(app_main.enterprise_readiness_check(db=db_session))
    assert resp.status_code == 503
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["status"] == "unhealthy"
    assert payload["redis"] == "UNAVAILABLE"
    assert payload["queue"] == "UNAVAILABLE"
    assert payload["workers"] == "UNAVAILABLE"


def test_readiness_async_enabled_redis_available_missing_worker_fails(monkeypatch, db_session):
    no_worker_pool = FakeAsyncRedisPool(queue_depth=0, worker_count=0)
    _configure_readiness_env(monkeypatch, async_enabled=True, require_worker=True, pool=no_worker_pool)

    resp = _run_async(app_main.enterprise_readiness_check(db=db_session))
    assert resp.status_code == 503
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["status"] == "unhealthy"
    assert payload["redis"] == "healthy"
    assert payload["queue"] == "healthy"
    assert payload["workers"] == "UNAVAILABLE"


def test_readiness_contradictory_flags_redis_unavailable_fails(monkeypatch, db_session):
    down_pool = FakeAsyncRedisPool(ping_error=ConnectionError("redis down"))
    _configure_readiness_env(monkeypatch, async_enabled=False, require_worker=True, pool=down_pool)

    resp = _run_async(app_main.enterprise_readiness_check(db=db_session))
    assert resp.status_code == 503
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["status"] == "unhealthy"
    assert payload["redis"] == "UNAVAILABLE"
    assert payload["queue"] == "UNAVAILABLE"
    assert payload["workers"] == "UNAVAILABLE"


@pytest.mark.parametrize("worker_count", [0, 1])
def test_readiness_contradictory_flags_redis_available_fails(monkeypatch, db_session, worker_count):
    up_pool = FakeAsyncRedisPool(queue_depth=0, worker_count=worker_count)
    _configure_readiness_env(monkeypatch, async_enabled=False, require_worker=True, pool=up_pool)

    resp = _run_async(app_main.enterprise_readiness_check(db=db_session))
    assert resp.status_code == 503
    payload = json.loads(resp.body.decode("utf-8"))
    assert payload["status"] == "unhealthy"
    assert payload["redis"] == "healthy"
    assert payload["queue"] == "UNAVAILABLE"
    assert payload["workers"] == "UNAVAILABLE"
    assert "healthy" not in payload["workers"]


# ---------------------------------------------------------------------------
# 4 - 9. Sync Ingestion, Independent Session Lifecycle, Rollback, Governance, Audit, Async
# ---------------------------------------------------------------------------


def _seed_service_graph(db):
    org = Organization(name="Render Demo Org", slug=f"render-demo-{uuid.uuid4().hex[:6]}")
    db.add(org)
    db.flush()

    prj = Project(name="Core API", organization_id=org.id)
    db.add(prj)
    db.flush()

    env = Environment(name="Production", project_id=prj.id)
    db.add(env)
    db.flush()

    flow = BusinessFlow(name="Checkout", environment_id=env.id, is_active=True)
    db.add(flow)
    db.flush()

    svc = Service(name="payment-gateway", environment_id=env.id, criticality="HIGH", health_status="HEALTHY")
    db.add(svc)
    db.flush()

    src = TelemetrySource(organization_id=org.id, name="otel-demo", source_type="OTLP", is_active=True)
    db.add(src)
    db.commit()
    return org, svc, flow, src


def test_telemetry_ingestion_in_production_sync_mode_completes_pipeline(monkeypatch, db_session):
    org, svc, flow, src = _seed_service_graph(db_session)
    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(app_main.settings, "ENABLE_ASYNC_WORKERS", False)
    monkeypatch.setattr(app_main.settings, "REQUIRE_ACTIVE_WORKER_FOR_INGEST", False)

    collector = TelemetryCollectorService(db_session)
    req = TelemetryIngestRequest(
        source_id=src.id,
        organization_id=org.id,
        service_id=svc.id,
        business_flow_id=flow.id,
        event_type="METRIC",
        metric_name="latency",
        latency_ms=140.0,
        error_count=0,
        request_count=20,
        status_code=200,
        trace_id=f"tr-{uuid.uuid4().hex[:8]}",
        span_id=f"sp-{uuid.uuid4().hex[:8]}",
    )
    res = _run_async(collector.ingest(req, organization_id=org.id, request_id="req-sync-1"))
    assert res.status == "ACCEPTED"

    job = db_session.query(TelemetryJobRecord).filter(TelemetryJobRecord.event_id == res.event_id).first()
    assert job is not None
    assert job.status == "COMPLETED"


def test_scheduled_remediation_uses_independent_session_and_closes_on_success_and_error(
    monkeypatch, db_session
):
    org, svc, _flow, _src = _seed_service_graph(db_session)
    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(app_main.settings, "GOVERNANCE_HMAC_SECRET", STRONG_HMAC)
    monkeypatch.setattr(app_main.settings, "ENABLE_ASYNC_WORKERS", False)

    inc_id = f"INC-{uuid.uuid4().hex[:6].upper()}"
    inc = IncidentRecord(
        id=inc_id,
        organization_id=org.id,
        service_id=svc.id,
        service_name=svc.name,
        title="Latency Spike",
        severity="HIGH",
        status="OPEN",
    )
    gov = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc_id,
        service_name=svc.name,
        remediation_plan_id="REM-001",
        action_title="Restart payment worker pool",
        risk_level="LOW",
        sign_off_level="TEAM_LEAD",
        status="APPROVED",
        reviewer="demo@rootguard.io",
        justification="Approved for sync test",
    )
    exec_rec = RemediationExecutionRecord(
        id=f"EXEC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc_id,
        remediation_plan_id="REM-001",
        governance_request_id=gov.id,
        status="PENDING",
        current_step=0,
        total_steps=1,
        step_details=[{"step_number": 1, "action": "Restart pool", "status": "PENDING"}],
    )
    db_session.add_all([inc, gov, exec_rec])
    db_session.commit()
    exec_id = exec_rec.id
    org_id_str = str(org.id)
    src_id = _src.id
    svc_id = svc.id
    svc_name = svc.name
    inc_id_str = inc_id
    gov_id_str = gov.id

    # Spy on SessionLocal created inside remediation_worker (must open and close independently)
    base_factory = remediation_worker_mod.SessionLocal
    session_events = {"opened": 0, "closed": 0, "rolled_back": 0}

    class SpySession:
        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, item):
            return getattr(self._inner, item)

        def rollback(self):
            session_events["rolled_back"] += 1
            return self._inner.rollback()

        def close(self):
            session_events["closed"] += 1
            return self._inner.close()

    def spy_factory():
        session_events["opened"] += 1
        return SpySession(base_factory())

    monkeypatch.setattr(remediation_worker_mod, "SessionLocal", spy_factory)

    # 1. Close caller session BEFORE scheduled worker runs (simulates request session closing)
    db_session.close()
    ok = _run_async(
        remediation_worker_mod.process_remediation_execution_closed_loop(
            {}, exec_id, org_id_str
        )
    )
    assert ok is False
    assert session_events["opened"] == 1
    assert session_events["closed"] == 1

    # Verify independent session persisted VERIFYING without caller session, then finalize using persisted telemetry
    from datetime import timedelta
    from app.models.telemetry import TelemetryEvent
    from app.services.remediation_executor import RemediationExecutorService

    verify_db = base_factory()
    try:
        refreshed = verify_db.query(RemediationExecutionRecord).filter(
            RemediationExecutionRecord.id == exec_id
        ).first()
        assert refreshed is not None
        assert refreshed.status == "VERIFYING"
        assert refreshed.verification_started_at is not None

        for idx in range(3):
            ev_ts = refreshed.verification_started_at + timedelta(seconds=idx + 1)
            verify_db.add(
                TelemetryEvent(
                    organization_id=uuid.UUID(org_id_str),
                    source_id=src_id,
                    service_id=svc_id,
                    event_type="METRIC",
                    metric_name="http_latency",
                    latency_ms=30.0,
                    status_code=200,
                    error_count=0,
                    request_count=1,
                    payload_json={"service_name": svc_name},
                    timestamp=ev_ts,
                    created_at=ev_ts,
                )
            )
        verify_db.commit()

        decision = _run_async(
            RemediationExecutorService().evaluate_and_finalize_verification(
                db=verify_db,
                execution_id=exec_id,
                organization_id=uuid.UUID(org_id_str),
                evaluated_at=refreshed.verification_started_at + timedelta(seconds=5),
            )
        )
        assert decision.outcome.value == "VERIFIED_PASS"
        verify_db.refresh(refreshed)
        assert refreshed.status == "SUCCESS"
    finally:
        verify_db.close()

    # 2. On execution failure, independent session must roll back, mark FAILED, and close
    fail_exec_id = f"EXEC-{uuid.uuid4().hex[:6].upper()}"
    fail_exec = RemediationExecutionRecord(
        id=fail_exec_id,
        organization_id=uuid.UUID(org_id_str),
        incident_id=inc_id_str,
        remediation_plan_id="REM-002",
        governance_request_id=gov_id_str,
        status="PENDING",
        current_step=0,
        total_steps=1,
        step_details=[{"step_number": 1, "action": "Fail test", "status": "PENDING"}],
    )
    setup_db = base_factory()
    setup_db.add(fail_exec)
    setup_db.commit()
    setup_db.close()

    async def boom_execute(*args, **kwargs):
        raise RuntimeError("simulated executor crash")

    monkeypatch.setattr(
        "app.services.remediation_executor.RemediationExecutorService.execute_remediation",
        boom_execute,
    )
    fail_res = _run_async(
        remediation_worker_mod.process_remediation_execution_closed_loop(
            {}, fail_exec_id, org_id_str
        )
    )
    assert fail_res is False
    assert session_events["opened"] == 2
    assert session_events["closed"] == 2
    assert session_events["rolled_back"] >= 1

    check_db = base_factory()
    try:
        failed_row = check_db.query(RemediationExecutionRecord).filter(
            RemediationExecutionRecord.id == fail_exec_id
        ).first()
        assert failed_row is not None
        assert failed_row.status == "FAILED"
        assert "simulated executor crash" in (failed_row.last_error or "")
    finally:
        check_db.close()


def test_governance_approve_and_remediation_retry_do_not_pass_request_db_to_scheduled_task(
    monkeypatch, db_session
):
    org, svc, _flow, _src = _seed_service_graph(db_session)
    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(app_main.settings, "GOVERNANCE_HMAC_SECRET", STRONG_HMAC)
    monkeypatch.setattr(app_main.settings, "ENABLE_ASYNC_WORKERS", False)

    user = User(
        email=f"lead-{uuid.uuid4().hex[:6]}@enterprise.io",
        hashed_password="hash",
        full_name="SRE Lead",
        is_active=True,
    )
    from app.models.identity import OrganizationMember, Role

    role = Role(name="Owner", code="owner", organization_id=org.id)
    db_session.add_all([user, role])
    db_session.flush()
    db_session.add(OrganizationMember(user_id=user.id, organization_id=org.id, role_id=role.id))

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        service_id=svc.id,
        service_name=svc.name,
        title="Error Budget Burn",
        severity="LOW",
        status="OPEN",
    )
    gov = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        service_name=svc.name,
        remediation_plan_id="REM-PLAN-1",
        action_title="Scale replicas",
        risk_level="LOW",
        sign_off_level="TEAM_LEAD",
        status="PENDING",
    )
    db_session.add_all([inc, gov])
    db_session.commit()

    captured_calls = []

    async def fake_worker(*args, **kwargs):
        captured_calls.append((args, kwargs))
        return True

    monkeypatch.setattr(governance_api, "process_remediation_execution_closed_loop", fake_worker)
    monkeypatch.setattr(remediation_worker_mod, "process_remediation_execution_closed_loop", fake_worker)

    async def _run_approve_and_retry():
        resp = await governance_api.submit_governance_decision(
            request_id=gov.id,
            req=GovernanceDecisionRequest(decision="APPROVE", reviewer="Owner", justification="Go"),
            current_user=user,
            db=db_session,
        )
        assert resp.status == "APPROVED"
        await asyncio.sleep(0)

        exec_rec = db_session.query(RemediationExecutionRecord).filter(
            RemediationExecutionRecord.governance_request_id == gov.id
        ).first()
        assert exec_rec is not None
        exec_rec.status = "FAILED"
        db_session.commit()

        await remediation_api.retry_remediation_execution(
            execution_id=exec_rec.id,
            req=RemediationRetryRequest(reason="Retry sync test"),
            current_user=user,
            db=db_session,
        )
        await asyncio.sleep(0)

    _run_async(_run_approve_and_retry())

    assert len(captured_calls) == 2
    for _args, kwargs in captured_calls:
        assert "db" not in kwargs or kwargs["db"] is None

    # Audit chain verification remains enforced in production
    audit_res = AuditChainService.verify_organization_chain(db_session, org.id)
    assert audit_res.status == "VALID"


def test_remediation_still_blocks_unapproved_requests_and_enforces_audit_in_sync_mode(
    monkeypatch, db_session
):
    org, svc, _flow, _src = _seed_service_graph(db_session)
    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(app_main.settings, "GOVERNANCE_HMAC_SECRET", STRONG_HMAC)
    monkeypatch.setattr(app_main.settings, "ENABLE_ASYNC_WORKERS", False)

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        service_id=svc.id,
        service_name=svc.name,
        title="Blocked Execution Test",
        severity="HIGH",
        status="OPEN",
    )
    pending_gov = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        service_name=svc.name,
        remediation_plan_id="REM-BLOCK",
        action_title="Blocked without approval",
        risk_level="LOW",
        sign_off_level="TEAM_LEAD",
        status="PENDING",
    )
    exec_rec = RemediationExecutionRecord(
        id=f"EXEC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="REM-BLOCK",
        governance_request_id=pending_gov.id,
        status="PENDING",
        current_step=0,
        total_steps=1,
        step_details=[],
    )
    db_session.add_all([inc, pending_gov, exec_rec])
    db_session.commit()

    ok = _run_async(
        remediation_worker_mod.process_remediation_execution_closed_loop(
            {}, exec_rec.id, str(org.id)
        )
    )
    assert ok is False

    base_factory = remediation_worker_mod.SessionLocal
    check_db = base_factory()
    try:
        refreshed = check_db.query(RemediationExecutionRecord).filter(
            RemediationExecutionRecord.id == exec_rec.id
        ).first()
        assert refreshed is not None
        assert refreshed.status == "FAILED"
        assert "expected 'APPROVED'" in (refreshed.last_error or "")

        audit_res = AuditChainService.verify_organization_chain(check_db, org.id)
        assert audit_res.status == "VALID"
        assert audit_res.verified_count == 1
    finally:
        check_db.close()


def test_async_arq_mode_remains_preserved(monkeypatch):
    monkeypatch.setattr(app_main.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(app_main.settings, "ENABLE_ASYNC_WORKERS", True)
    monkeypatch.setattr(app_main.settings, "REQUIRE_ACTIVE_WORKER_FOR_INGEST", True)
    monkeypatch.setattr(task_queue_mod, "RedisSettings", _StrictFakeRedisSettings)
    healthy_pool = FakeAsyncRedisPool(queue_depth=0, worker_count=1)
    monkeypatch.setattr(task_queue_mod, "create_pool", lambda _rs: asyncio.sleep(0, result=healthy_pool))

    svc = TaskQueueService()
    queued = _run_async(
        svc.enqueue_telemetry_job(uuid.uuid4(), uuid.uuid4(), latency_ms=50.0, status_code=200, error_count=0)
    )
    assert queued is True
    assert len(healthy_pool.enqueued) == 1
