"""Stage 1A.2.5-B regression tests for stalled remediation execution recovery and concurrency safety."""

import asyncio
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import os
import threading
import uuid

from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.main as app_main
import app.workers.arq_worker as arq_worker
import app.workers.remediation_worker as remediation_worker_mod
from app.core.config import Settings, settings
from app.core.security import create_access_token, get_password_hash
from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import Organization, OrganizationMember, Permission, Role, User
from app.models.incident import IncidentRecord
from app.models.project_management import Environment, Project, Service
from app.models.remediation import RemediationExecutionRecord
from app.schemas.events import RootGuardEventType
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import DistributedEventBroker
from app.services.remediation_executor import RemediationExecutorService
from app.services.remediation_reconciliation import RemediationReconciliationService
from app.services.task_queue import TaskQueueService
from app.services.telemetry_job_reaper import TelemetryJobWatchdog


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


def _seed_execution(
    db_session,
    *,
    exec_status: str = "EXECUTING",
    inc_status: str = "EXECUTING_REMEDIATION",
    gov_status: str = "APPROVED",
    current_step: int = 0,
    total_steps: int = 3,
    last_heartbeat: datetime | None = None,
    set_heartbeat_none: bool = False,
    started_at: datetime | None = None,
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
    retry_count: int = 0,
    max_retries: int = 3,
    existing_logs: str | None = "[initial] approved",
):
    org = Organization(name="Stalled Org", slug=f"stalled-org-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.flush()

    proj = Project(name="Core", organization_id=org.id)
    db_session.add(proj)
    db_session.flush()

    env = Environment(name="prod", project_id=proj.id)
    db_session.add(env)
    db_session.flush()

    svc = Service(name="payment-gateway", environment_id=env.id, health_status="DEGRADED")
    db_session.add(svc)
    db_session.flush()

    user = User(
        email=f"stalled-op-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("StrongTestPass!2026"),
        full_name="Stalled Recovery Operator",
        is_active=True,
    )
    role = Role(name="Owner", code="owner", organization_id=org.id)
    perm = db_session.query(Permission).filter(Permission.code == "remediation:execute").first()
    if not perm:
        perm = Permission(
            name="Remediation Execute",
            code="remediation:execute",
            description="Execute remediation",
        )
        db_session.add(perm)
        db_session.flush()

    db_session.add_all([user, role])
    db_session.flush()
    role.permissions.append(perm)
    db_session.add(OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role.id))

    now = datetime.now(timezone.utc)
    eff_created = created_at or (now - timedelta(seconds=600))
    eff_updated = updated_at or eff_created
    eff_hb = None if set_heartbeat_none else (last_heartbeat if last_heartbeat is not None else eff_created)
    eff_started = started_at if started_at is not None else (eff_created if exec_status == "EXECUTING" else None)

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        service_id=svc.id,
        service_name=svc.name,
        title="Payment Latency Incident",
        severity="HIGH",
        status=inc_status,
        created_at=eff_created - timedelta(minutes=1),
    )
    gov = GovernanceApprovalRequest(
        id=f"REQ-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        service_name=svc.name,
        remediation_plan_id=f"PLAN-{uuid.uuid4().hex[:4].upper()}",
        action_title="Recycle Pool & Scale Out",
        risk_level="HIGH",
        sign_off_level="SRE_MANAGER",
        status=gov_status,
        created_at=eff_created - timedelta(minutes=1),
    )

    steps = []
    for i in range(total_steps):
        completed = i < current_step
        steps.append(
            {
                "step_number": i + 1,
                "name": f"Step {i + 1}",
                "action": "SCALE_OUT",
                "target": f"svc-target-{i + 1}",
                "simulated_command": f"simulated_step_{i + 1}",
                **({"status": "COMPLETED", "executed_at": eff_created.isoformat()} if completed else {"status": "PENDING"}),
            }
        )

    exec_rec = RemediationExecutionRecord(
        id=f"REM-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id=gov.remediation_plan_id,
        governance_request_id=gov.id,
        status=exec_status,
        current_step=current_step,
        total_steps=total_steps,
        step_details=steps,
        execution_logs=existing_logs,
        health_verification_status=None,
        health_score_post=None,
        started_at=eff_started,
        completed_at=None,
        last_heartbeat=eff_hb,
        retry_count=retry_count,
        max_retries=max_retries,
        created_at=eff_created,
        updated_at=eff_updated,
    )
    db_session.add_all([inc, gov, exec_rec])
    db_session.commit()

    # Enforce explicit stale updated_at bypassing ORM onupdate if caller supplied custom timestamp
    if updated_at is not None or created_at is not None:
        target_upd = updated_at or created_at
        db_session.query(RemediationExecutionRecord).filter(
            RemediationExecutionRecord.id == exec_rec.id
        ).update({"updated_at": target_upd, "created_at": eff_created}, synchronize_session=False)
        db_session.commit()
        db_session.refresh(exec_rec)

    return {
        "org": org,
        "proj": proj,
        "env": env,
        "svc": svc,
        "user": user,
        "role": role,
        "inc": inc,
        "gov": gov,
        "exec": exec_rec,
        "token": create_access_token(user.id),
    }


def test_config_stalled_timeout_defaults_and_bounds():
    assert settings.REMEDIATION_PENDING_STALE_SECONDS == 300
    assert settings.REMEDIATION_EXECUTING_STALE_SECONDS == 300
    with pytest.raises(ValidationError):
        Settings(REMEDIATION_PENDING_STALE_SECONDS=0)
    with pytest.raises(ValidationError):
        Settings(REMEDIATION_EXECUTING_STALE_SECONDS=86401)


@pytest.mark.parametrize(
    "case_name,exec_status,set_hb_none,current_step",
    [
        ("stale_pending_null_heartbeat", "PENDING", True, 0),
        ("stale_pending_old_heartbeat", "PENDING", False, 0),
        ("stale_queued", "QUEUED", False, 0),
        ("stale_executing_step_0", "EXECUTING", False, 0),
        ("stale_executing_partial_steps", "EXECUTING", False, 2),
    ],
)
def test_basic_stalled_execution_recovery_fails_closed(
    db_session, monkeypatch, case_name, exec_status, set_hb_none, current_step
):
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=450)
    events = _spy_sse(monkeypatch)
    ctx = _seed_execution(
        db_session,
        exec_status=exec_status,
        inc_status="EXECUTING_REMEDIATION",
        current_step=current_step,
        last_heartbeat=stale_ts,
        set_heartbeat_none=set_hb_none,
        created_at=stale_ts,
        updated_at=stale_ts,
        retry_count=1,
    )

    reconciler = RemediationReconciliationService()
    reaped = _run(reconciler.reconcile_stalled_executions(db_session, evaluated_at=now))
    assert reaped == 1, f"Expected stalled case '{case_name}' to be recovered"

    db_session.expire_all()
    rec = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.id == ctx["exec"].id).first()
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx["inc"].id).first()
    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == ctx["org"].id).all()

    assert rec.status == "FAILED"
    assert rec.completed_at is not None
    assert rec.last_heartbeat is not None
    assert rec.retry_count == 1
    assert rec.current_step == current_step
    assert rec.health_verification_status is None
    assert rec.health_score_post is None
    assert "timed out" in (rec.last_error or "").lower()
    assert "[EXECUTION STALLED / TIMED OUT]" in (rec.execution_logs or "")
    assert "[initial] approved" in (rec.execution_logs or "")

    assert inc.status == "ESCALATED_MANUAL_INTERVENTION"
    assert len(audits) == 1
    assert audits[0].event_type == "REMEDIATION_EXECUTION_TIMED_OUT"
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"

    assert [e[0] for e in events] == [
        RootGuardEventType.GOVERNANCE_AUDIT_LOG_APPENDED,
        RootGuardEventType.INCIDENT_STATUS_CHANGED,
    ]


def test_fresh_active_and_terminal_executions_are_not_reaped(db_session, monkeypatch):
    now = datetime.now(timezone.utc)
    fresh_ts = now - timedelta(seconds=60)
    old_created = now - timedelta(seconds=900)
    events = _spy_sse(monkeypatch)

    c_pending = _seed_execution(
        db_session, exec_status="PENDING", last_heartbeat=fresh_ts, created_at=old_created, updated_at=fresh_ts
    )
    c_queued = _seed_execution(
        db_session, exec_status="QUEUED", last_heartbeat=fresh_ts, created_at=old_created, updated_at=fresh_ts
    )
    # Old created_at/started_at, but active recent heartbeat -> legitimately long-running
    c_exec = _seed_execution(
        db_session,
        exec_status="EXECUTING",
        current_step=1,
        last_heartbeat=fresh_ts,
        started_at=old_created,
        created_at=old_created,
        updated_at=fresh_ts,
    )
    c_failed = _seed_execution(
        db_session, exec_status="FAILED", inc_status="ESCALATED_MANUAL_INTERVENTION", created_at=old_created
    )
    # Already RESOLVED incident with stale execution -> execution moves FAILED, incident NEVER downgraded
    c_resolved = _seed_execution(
        db_session, exec_status="EXECUTING", inc_status="RESOLVED", created_at=old_created, updated_at=old_created
    )

    reconciler = RemediationReconciliationService()
    reaped = _run(reconciler.reconcile_stalled_executions(db_session, evaluated_at=now))
    assert reaped == 1  # Only c_resolved's stale execution was reaped

    db_session.expire_all()
    assert db_session.get(RemediationExecutionRecord, c_pending["exec"].id).status == "PENDING"
    assert db_session.get(RemediationExecutionRecord, c_queued["exec"].id).status == "QUEUED"
    assert db_session.get(RemediationExecutionRecord, c_exec["exec"].id).status == "EXECUTING"
    assert db_session.get(RemediationExecutionRecord, c_failed["exec"].id).status == "FAILED"

    resolved_exec = db_session.get(RemediationExecutionRecord, c_resolved["exec"].id)
    resolved_inc = db_session.get(IncidentRecord, c_resolved["inc"].id)
    assert resolved_exec.status == "FAILED"
    assert resolved_inc.status == "RESOLVED"
    # Incident did not change -> only audit SSE emitted, NOT INCIDENT_STATUS_CHANGED
    assert [e[0] for e in events] == [RootGuardEventType.GOVERNANCE_AUDIT_LOG_APPENDED]


def test_audit_failure_rolls_back_recovery_and_emits_no_sse(db_session, monkeypatch):
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=500)
    events = _spy_sse(monkeypatch)
    ctx = _seed_execution(
        db_session, exec_status="EXECUTING", inc_status="EXECUTING_REMEDIATION", created_at=stale_ts
    )

    def _boom_audit(*args, **kwargs):
        raise RuntimeError("Simulated HMAC audit persistence error")

    monkeypatch.setattr(AuditChainService, "create_audit_entry", _boom_audit)

    reconciler = RemediationReconciliationService()
    reaped = _run(reconciler.reconcile_stalled_executions(db_session, evaluated_at=now))
    assert reaped == 0
    assert events == []

    db_session.expire_all()
    rec = db_session.get(RemediationExecutionRecord, ctx["exec"].id)
    inc = db_session.get(IncidentRecord, ctx["inc"].id)
    assert rec.status == "EXECUTING"
    assert inc.status == "EXECUTING_REMEDIATION"


def test_incident_sse_omitted_when_incident_already_escalated(db_session, monkeypatch):
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=500)
    events = _spy_sse(monkeypatch)
    ctx = _seed_execution(
        db_session,
        exec_status="PENDING",
        inc_status="ESCALATED_MANUAL_INTERVENTION",
        created_at=stale_ts,
    )

    reconciler = RemediationReconciliationService()
    reaped = _run(reconciler.reconcile_stalled_executions(db_session, evaluated_at=now))
    assert reaped == 1
    assert [e[0] for e in events] == [RootGuardEventType.GOVERNANCE_AUDIT_LOG_APPENDED]


def test_concurrent_reconciliation_attempts_produce_single_audit_and_sse(db_session, monkeypatch):
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=500)
    events = _spy_sse(monkeypatch)
    ctx = _seed_execution(db_session, exec_status="PENDING", created_at=stale_ts)

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind())
    reconciler = RemediationReconciliationService()

    async def _attempt():
        s = SessionLocal()
        try:
            return await reconciler.reconcile_stalled_executions(s, evaluated_at=now)
        finally:
            s.close()

    async def _race():
        return await asyncio.gather(_attempt(), _attempt())

    r1, r2 = _run(_race())
    assert r1 + r2 == 1
    assert len(events) == 2

    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == ctx["org"].id).all()
    assert len(audits) == 1
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"


def test_late_worker_step_cannot_overwrite_reaped_failed_state(db_session, monkeypatch):
    """Simulate a slow worker resuming after reaper marked its EXECUTING row FAILED."""
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=500)
    events = _spy_sse(monkeypatch)
    ctx = _seed_execution(
        db_session,
        exec_status="EXECUTING",
        inc_status="EXECUTING_REMEDIATION",
        current_step=0,
        total_steps=3,
        created_at=stale_ts,
    )

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind())
    reaper_session = SessionLocal()
    reconciler = RemediationReconciliationService()
    executor = RemediationExecutorService()

    orig_publish = DistributedEventBroker.publish_event
    reaped_triggered = {"done": False}

    async def _reap_between_steps(self, envelope):
        # Right after Step 1 commits, stall reaper fires from another session and marks row FAILED
        if (
            envelope.eventType == RootGuardEventType.REMEDIATION_STEP_COMPLETED
            and envelope.payload.get("current_step") == 1
            and not reaped_triggered["done"]
        ):
            reaped_triggered["done"] = True
            reaped = await reconciler.reconcile_stalled_executions(
                reaper_session,
                evaluated_at=now + timedelta(seconds=900),
            )
            assert reaped == 1
        return await orig_publish(self, envelope)

    monkeypatch.setattr(DistributedEventBroker, "publish_event", _reap_between_steps)

    try:
        result = _run(executor.execute_remediation(db_session, ctx["exec"].id, ctx["org"].id))
        assert result is False
    finally:
        reaper_session.close()

    assert reaped_triggered["done"] is True
    db_session.expire_all()
    final_rec = db_session.get(RemediationExecutionRecord, ctx["exec"].id)
    final_inc = db_session.get(IncidentRecord, ctx["inc"].id)

    assert final_rec.status == "FAILED"
    assert final_rec.current_step == 1  # Stopped cleanly before persisting step 2 or 3
    assert final_rec.health_verification_status is None
    assert final_rec.verification_started_at is None
    assert "[EXECUTION STALLED / TIMED OUT]" in (final_rec.execution_logs or "")
    assert "[SIMULATED STEP 2/3]" not in (final_rec.execution_logs or "")
    assert final_inc.status == "ESCALATED_MANUAL_INTERVENTION"
    assert not any(
        e[0] == RootGuardEventType.REMEDIATION_STEP_COMPLETED and e[1].get("current_step", 0) > 1
        for e in events
    )


def test_late_worker_delivery_cannot_restart_failed_execution(db_session, monkeypatch):
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=500)
    _spy_sse(monkeypatch)
    ctx = _seed_execution(db_session, exec_status="QUEUED", created_at=stale_ts)

    reconciler = RemediationReconciliationService()
    assert _run(reconciler.reconcile_stalled_executions(db_session, evaluated_at=now)) == 1

    # Late ARQ / local worker run must cleanly no-op on FAILED record
    ran = _run(
        remediation_worker_mod.process_remediation_execution_closed_loop(
            {}, ctx["exec"].id, str(ctx["org"].id), db=db_session
        )
    )
    assert ran is False
    db_session.expire_all()
    rec = db_session.get(RemediationExecutionRecord, ctx["exec"].id)
    assert rec.status == "FAILED"
    assert rec.current_step == 0


def test_partially_completed_execution_is_not_replayed_by_reconciliation(db_session, monkeypatch):
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=500)
    _spy_sse(monkeypatch)
    ctx = _seed_execution(
        db_session,
        exec_status="EXECUTING",
        current_step=1,
        total_steps=3,
        created_at=stale_ts,
    )

    called_execute = []

    async def _fail_if_executed(*args, **kwargs):
        called_execute.append(True)
        raise AssertionError("Reconciliation must never automatically replay partial executions")

    monkeypatch.setattr(RemediationExecutorService, "execute_remediation", _fail_if_executed)

    reconciler = RemediationReconciliationService()
    assert _run(reconciler.reconcile_stalled_executions(db_session, evaluated_at=now)) == 1
    assert called_execute == []

    db_session.expire_all()
    rec = db_session.get(RemediationExecutionRecord, ctx["exec"].id)
    assert rec.status == "FAILED"
    assert rec.current_step == 1


def test_cross_tenant_isolation_batch_bounds_and_null_heartbeat_fallback(db_session, monkeypatch):
    now = datetime.now(timezone.utc)
    stale_old = now - timedelta(seconds=800)
    stale_mid = now - timedelta(seconds=700)
    stale_new = now - timedelta(seconds=600)
    fresh_fallback = now - timedelta(seconds=50)
    _spy_sse(monkeypatch)

    # Tenant A: mismatched incident belongs to Tenant B -> Tenant B's incident must NEVER be touched
    ctx_a = _seed_execution(
        db_session,
        exec_status="PENDING",
        created_at=stale_old,
        updated_at=stale_old,
        set_heartbeat_none=True,
    )
    ctx_b = _seed_execution(
        db_session,
        exec_status="PENDING",
        inc_status="AWAITING_APPROVAL",
        created_at=fresh_fallback,
        updated_at=fresh_fallback,
        set_heartbeat_none=True,
    )
    db_session.query(RemediationExecutionRecord).filter(
        RemediationExecutionRecord.id == ctx_a["exec"].id
    ).update({"incident_id": ctx_b["inc"].id, "updated_at": stale_old}, synchronize_session=False)
    db_session.commit()

    # Additional stale records for batch ordering check
    c2 = _seed_execution(db_session, exec_status="QUEUED", created_at=stale_mid, updated_at=stale_mid, set_heartbeat_none=True)
    c3 = _seed_execution(db_session, exec_status="EXECUTING", created_at=stale_new, updated_at=stale_new, set_heartbeat_none=True)

    reconciler = RemediationReconciliationService()
    first_batch = _run(reconciler.reconcile_stalled_executions(db_session, batch_size=2, evaluated_at=now))
    assert first_batch == 2

    db_session.expire_all()
    assert db_session.get(RemediationExecutionRecord, ctx_a["exec"].id).status == "FAILED"
    assert db_session.get(RemediationExecutionRecord, c2["exec"].id).status == "FAILED"
    assert db_session.get(RemediationExecutionRecord, c3["exec"].id).status == "EXECUTING"  # Excluded by batch=2
    # Cross-tenant Incident B remained untouched; NULL-heartbeat fresh Tenant B execution stayed PENDING
    assert db_session.get(IncidentRecord, ctx_b["inc"].id).status == "AWAITING_APPROVAL"
    assert db_session.get(RemediationExecutionRecord, ctx_b["exec"].id).status == "PENDING"

    second_batch = _run(reconciler.reconcile_stalled_executions(db_session, batch_size=2, evaluated_at=now))
    assert second_batch == 1
    assert db_session.get(RemediationExecutionRecord, c3["exec"].id).status == "FAILED"


def test_arq_watchdog_and_workerless_loops_invoke_stalled_recovery_with_failure_isolation(
    db_session, monkeypatch
):
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind())
    order = []

    @contextmanager
    def _db_ctx():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    # 1. ARQ watchdog invokes stalled recovery even if VERIFYING reconciliation raises
    monkeypatch.setattr(TelemetryJobWatchdog, "reap_stuck_processing_jobs", lambda self, db: order.append("telemetry") or 0)

    async def _fail_verifying(self, db, **kwargs):
        order.append("verifying_err")
        raise RuntimeError("Simulated verifying sweep error")

    async def _ok_stalled(self, db, **kwargs):
        order.append("stalled_ok")
        return 1

    monkeypatch.setattr(RemediationReconciliationService, "reconcile_expired_verifications", _fail_verifying)
    monkeypatch.setattr(RemediationReconciliationService, "reconcile_stalled_executions", _ok_stalled)

    async def _run_arq_once():
        ev = asyncio.Event()

        async def _trigger_stop():
            await asyncio.sleep(0.05)
            ev.set()

        t = asyncio.create_task(_trigger_stop())
        await arq_worker._watchdog_reaper_loop(_db_ctx, interval_seconds=5, shutdown_event=ev)
        await t

    _run(_run_arq_once())
    assert order == ["telemetry", "verifying_err", "stalled_ok"]

    # 2. Workerless reconciliation loop preserves VERIFYING recovery even when stalled recovery raises
    order.clear()

    async def _ok_verifying(self, db, **kwargs):
        order.append("verifying_ok")
        return 1

    async def _fail_stalled(self, db, **kwargs):
        order.append("stalled_err")
        raise RuntimeError("Simulated stalled sweep error")

    monkeypatch.setattr(RemediationReconciliationService, "reconcile_expired_verifications", _ok_verifying)
    monkeypatch.setattr(RemediationReconciliationService, "reconcile_stalled_executions", _fail_stalled)

    async def _run_workerless_once():
        ev, task = app_main.start_workerless_remediation_reconciliation(
            _db_ctx, interval_seconds=0.02, batch_size=10
        )
        await asyncio.sleep(0.08)
        await app_main.stop_workerless_remediation_reconciliation(ev, task)

    _run(_run_workerless_once())
    assert "verifying_ok" in order
    assert "stalled_err" in order


def test_operator_retry_succeeds_after_stalled_recovery_with_fresh_arq_job_id(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    _spy_sse(monkeypatch)
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=500)
    ctx = _seed_execution(
        db_session,
        exec_status="EXECUTING",
        current_step=2,
        total_steps=3,
        created_at=stale_ts,
        retry_count=0,
    )

    reconciler = RemediationReconciliationService()
    assert _run(reconciler.reconcile_stalled_executions(db_session, evaluated_at=now)) == 1

    captured_jobs = []

    class _FakePool:
        async def ping(self):
            return True

        async def llen(self, _queue):
            return 0

        async def scan(self, cursor=0, match=None, count=100):
            return (0, [b"worker-1"])

        async def enqueue_job(self, fn_name, execution_id, org_id, _job_id=None):
            captured_jobs.append((fn_name, execution_id, org_id, _job_id))
            return object()

    fake_pool = _FakePool()

    async def _fake_get_pool(self):
        return fake_pool

    monkeypatch.setattr(TaskQueueService, "_get_pool", _fake_get_pool)

    resp = client.post(
        f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
        headers={"Authorization": f"Bearer {ctx['token']}"},
        json={"reason": "Retry after stalled worker recovery"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "PENDING"
    assert body["retry_count"] == 1
    assert body["current_step"] == 0
    for step in body["step_details"]:
        assert step["status"] == "PENDING"
        assert "executed_at" not in step

    assert captured_jobs == [
        (
            "process_remediation_execution_closed_loop",
            ctx["exec"].id,
            str(ctx["org"].id),
            f"rem-job-{ctx['exec'].id}-retry-1",
        )
    ]
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"


def _require_pg_url() -> str:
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
    return pg_url


def _extract_ids(ctx):
    return {
        "org_id": ctx["org"].id,
        "user_id": ctx["user"].id,
        "role_id": ctx["role"].id,
        "svc_id": ctx["svc"].id,
        "env_id": ctx["env"].id,
        "proj_id": ctx["proj"].id,
        "inc_id": ctx["inc"].id,
        "gov_id": ctx["gov"].id,
        "exec_id": ctx["exec"].id,
    }


def _cleanup_pg_ids(PgSession, ids):
    cleanup_db = PgSession()
    try:
        org_id = ids["org_id"]
        cleanup_db.query(RemediationExecutionRecord).filter(
            RemediationExecutionRecord.organization_id == org_id
        ).delete()
        cleanup_db.query(GovernanceAuditLog).filter(
            GovernanceAuditLog.organization_id == org_id
        ).delete()
        cleanup_db.query(GovernanceApprovalRequest).filter(
            GovernanceApprovalRequest.id == ids["gov_id"]
        ).delete()
        cleanup_db.query(IncidentRecord).filter(IncidentRecord.id == ids["inc_id"]).delete()
        cleanup_db.query(OrganizationMember).filter(OrganizationMember.user_id == ids["user_id"]).delete()
        cleanup_db.query(User).filter(User.id == ids["user_id"]).delete()
        cleanup_db.query(Role).filter(Role.id == ids["role_id"]).delete()
        cleanup_db.query(Service).filter(Service.id == ids["svc_id"]).delete()
        cleanup_db.query(Environment).filter(Environment.id == ids["env_id"]).delete()
        cleanup_db.query(Project).filter(Project.id == ids["proj_id"]).delete()
        cleanup_db.query(Organization).filter(Organization.id == org_id).delete()
        cleanup_db.commit()
    finally:
        cleanup_db.close()


def test_postgres_concurrent_stalled_reconciliation_single_winner(monkeypatch):
    """Test A: Two PostgreSQL reconciliation workers race on the same stalled execution."""
    pg_url = _require_pg_url()
    events = _spy_sse(monkeypatch)
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=600)

    pg_engine = create_engine(pg_url, pool_size=5, max_overflow=5)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    setup_db = PgSession()
    ids = None
    try:
        try:
            ctx = _seed_execution(setup_db, exec_status="EXECUTING", current_step=1, created_at=stale_ts)
            ids = _extract_ids(ctx)
        finally:
            setup_db.close()

        barrier = threading.Barrier(2)
        results = []
        errors = []
        lock = threading.Lock()

        def _worker():
            sess = PgSession()
            reconciler = RemediationReconciliationService()
            try:
                barrier.wait(timeout=10)
                cnt = asyncio.run(reconciler.reconcile_stalled_executions(sess, evaluated_at=now))
                with lock:
                    results.append(cnt)
            except Exception as exc:
                with lock:
                    errors.append(exc)
            finally:
                sess.close()

        t1 = threading.Thread(target=_worker)
        t2 = threading.Thread(target=_worker)
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)

        assert not t1.is_alive() and not t2.is_alive()
        assert errors == []
        assert sum(results) == 1
        assert len(events) == 2

        verify_db = PgSession()
        try:
            final_rec = (
                verify_db.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == ids["exec_id"])
                .first()
            )
            final_inc = (
                verify_db.query(IncidentRecord)
                .filter(IncidentRecord.id == ids["inc_id"])
                .first()
            )
            audits = (
                verify_db.query(GovernanceAuditLog)
                .filter(GovernanceAuditLog.organization_id == ids["org_id"])
                .all()
            )
            assert final_rec.status == "FAILED"
            assert final_inc.status == "ESCALATED_MANUAL_INTERVENTION"
            assert len(audits) == 1
            assert audits[0].event_type == "REMEDIATION_EXECUTION_TIMED_OUT"
            assert AuditChainService.verify_organization_chain(verify_db, ids["org_id"]).status == "VALID"
        finally:
            verify_db.close()
    finally:
        if ids is not None:
            _cleanup_pg_ids(PgSession, ids)
        pg_engine.dispose()


def test_postgres_concurrent_reaper_vs_finishing_worker_mutual_exclusion(monkeypatch):
    """Test B: Stalled reaper races against worker finishing EXECUTING -> VERIFYING on PostgreSQL."""
    pg_url = _require_pg_url()
    _spy_sse(monkeypatch)
    now = datetime.now(timezone.utc)
    stale_ts = now - timedelta(seconds=600)

    pg_engine = create_engine(pg_url, pool_size=5, max_overflow=5)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    setup_db = PgSession()
    ids = None
    try:
        try:
            # All steps already executed; worker will attempt Stage 3 EXECUTING -> VERIFYING transition
            ctx = _seed_execution(
                setup_db,
                exec_status="EXECUTING",
                current_step=3,
                total_steps=3,
                created_at=stale_ts,
            )
            ids = _extract_ids(ctx)
        finally:
            setup_db.close()

        barrier = threading.Barrier(2)
        reaper_counts = []
        worker_results = []
        errors = []
        lock = threading.Lock()

        def _reaper_thread():
            sess = PgSession()
            reconciler = RemediationReconciliationService()
            try:
                barrier.wait(timeout=10)
                cnt = asyncio.run(reconciler.reconcile_stalled_executions(sess, evaluated_at=now))
                with lock:
                    reaper_counts.append(cnt)
            except Exception as exc:
                with lock:
                    errors.append(exc)
            finally:
                sess.close()

        def _finishing_worker_thread():
            sess = PgSession()
            executor = RemediationExecutorService()
            try:
                barrier.wait(timeout=10)
                res = asyncio.run(executor.execute_remediation(sess, ids["exec_id"], ids["org_id"]))
                with lock:
                    worker_results.append(res)
            except Exception as exc:
                with lock:
                    errors.append(exc)
            finally:
                sess.close()

        t_reaper = threading.Thread(target=_reaper_thread)
        t_worker = threading.Thread(target=_finishing_worker_thread)
        t_reaper.start()
        t_worker.start()
        t_reaper.join(timeout=30)
        t_worker.join(timeout=30)

        assert not t_reaper.is_alive() and not t_worker.is_alive()
        assert errors == []
        assert len(reaper_counts) == 1
        assert len(worker_results) == 1

        verify_db = PgSession()
        try:
            final_rec = (
                verify_db.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == ids["exec_id"])
                .first()
            )
            final_inc = (
                verify_db.query(IncidentRecord)
                .filter(IncidentRecord.id == ids["inc_id"])
                .first()
            )
            audits = (
                verify_db.query(GovernanceAuditLog)
                .filter(GovernanceAuditLog.organization_id == ids["org_id"])
                .all()
            )
            assert AuditChainService.verify_organization_chain(verify_db, ids["org_id"]).status == "VALID"
            if reaper_counts[0] == 1:
                assert worker_results[0] is False
                assert final_rec.status == "FAILED"
                assert final_inc.status == "ESCALATED_MANUAL_INTERVENTION"
                assert [a.event_type for a in audits] == ["REMEDIATION_EXECUTION_TIMED_OUT"]
            else:
                assert final_rec.status == "VERIFYING"
                assert final_inc.status == "VERIFYING"
                assert audits == []
        finally:
            verify_db.close()
    finally:
        if ids is not None:
            _cleanup_pg_ids(PgSession, ids)
        pg_engine.dispose()
