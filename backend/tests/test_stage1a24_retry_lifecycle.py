"""Stage 1A.2.4-A regression tests for backend remediation retry lifecycle hardening."""

import asyncio
from datetime import datetime, timedelta, timezone
import os
import threading
import uuid

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1 import remediation as remediation_api
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import Organization, OrganizationMember, Permission, Role, User
from app.models.incident import IncidentRecord
from app.models.project_management import Environment, Project, Service
from app.models.remediation import RemediationExecutionRecord
from app.models.telemetry import TelemetryEvent, TelemetrySource
from app.schemas.events import RootGuardEventType
from app.schemas.remediation import RemediationRetryRequest
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import DistributedEventBroker
from app.services.remediation_executor import RemediationExecutorService
from app.services.task_queue import QueueUnavailableException, TaskQueueService
import app.workers.remediation_worker as remediation_worker_mod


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


def _seed_retry_context(
    db_session,
    *,
    exec_status: str = "FAILED_ROLLBACK",
    health_status: str = "FAILED",
    health_score_post: float | None = 31.5,
    retry_count: int = 0,
    max_retries: int = 3,
    gov_status: str = "APPROVED",
    sign_off_level: str = "TEAM_LEAD",
    inc_status: str = "ESCALATED_MANUAL_INTERVENTION",
    current_step: int = 2,
    steps_completed: bool = True,
):
    org = Organization(name="Retry Org", slug=f"retry-org-{uuid.uuid4().hex[:6]}")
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

    src = TelemetrySource(organization_id=org.id, name="otlp-retry", source_type="OTLP", is_active=True)
    db_session.add(src)
    db_session.flush()

    user = User(
        email=f"retry-op-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("StrongTestPass!2026"),
        full_name="Retry Operator",
        is_active=True,
    )
    role = Role(name="Owner", code="owner", organization_id=org.id)
    perm = db_session.query(Permission).filter(Permission.code == "remediation:execute").first()
    if not perm:
        perm = Permission(name="Remediation Execute", code="remediation:execute", description="Execute remediation")
        db_session.add(perm)
        db_session.flush()

    db_session.add_all([user, role])
    db_session.flush()
    role.permissions.append(perm)
    db_session.add(OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role.id))

    now = datetime.now(timezone.utc)
    stale_started = now - timedelta(minutes=10)
    stale_ver_start = now - timedelta(minutes=8)
    stale_ver_deadline = now - timedelta(minutes=6)
    stale_completed = now - timedelta(minutes=6)

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        service_id=svc.id,
        service_name=svc.name,
        title="Latency Incident",
        severity="HIGH",
        status=inc_status,
        created_at=stale_started - timedelta(minutes=1),
    )
    gov = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        service_name=svc.name,
        remediation_plan_id="PLAN-RETRY-1",
        action_title="Scale Pool",
        status=gov_status,
        sign_off_level=sign_off_level,
    )

    step_status = "COMPLETED" if steps_completed else "PENDING"
    exec_ts = stale_ver_start.isoformat() if steps_completed else None
    step_details = [
        {
            "step_number": 1,
            "name": "Enable Rate Limit",
            "action": "RATE_LIMIT",
            "target": "payment-gateway",
            "simulated_command": "simulated_rate_limit --service=payment-gateway",
            "status": step_status,
            **({"executed_at": exec_ts} if exec_ts else {}),
        },
        {
            "step_number": 2,
            "name": "Recycle Pool",
            "action": "RESTART_WORKERS",
            "target": "payment-gateway",
            "simulated_command": "simulated_recycle_pool --service=payment-gateway",
            "status": step_status,
            **({"executed_at": exec_ts} if exec_ts else {}),
        },
    ]

    exec_rec = RemediationExecutionRecord(
        id=f"REM-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="PLAN-RETRY-1",
        governance_request_id=gov.id,
        status=exec_status,
        current_step=current_step,
        total_steps=len(step_details),
        step_details=step_details,
        execution_logs="[initial attempt] failed",
        health_verification_status=health_status,
        health_score_post=health_score_post,
        verification_started_at=stale_ver_start,
        verification_deadline_at=stale_ver_deadline,
        started_at=stale_started,
        completed_at=stale_completed,
        last_heartbeat=stale_completed,
        last_error="Previous attempt failed",
        retry_count=retry_count,
        max_retries=max_retries,
    )
    db_session.add_all([inc, gov, exec_rec])
    db_session.commit()

    token = create_access_token(user.id)
    return {
        "org": org,
        "proj": proj,
        "env": env,
        "svc": svc,
        "src": src,
        "user": user,
        "role": role,
        "token": token,
        "inc": inc,
        "gov": gov,
        "exec": exec_rec,
    }


def test_retry_after_failed_rollback_resets_state_executes_all_steps_and_verifies_fresh_telemetry(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    events = _spy_sse(monkeypatch)
    ctx = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK", health_status="FAILED")
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    # Pre-retry aggregated incident state exposes retry and verification metadata
    pre_state = client.get(f"/api/v1/remediation/execution/by-incident/{ctx['inc'].id}", headers=headers)
    assert pre_state.status_code == 200
    pre_json = pre_state.json()
    assert pre_json["status"] == "FAILED_ROLLBACK"
    assert pre_json["retry_count"] == 0
    assert pre_json["max_retries"] == 3
    assert pre_json["last_error"] == "Previous attempt failed"
    assert pre_json["verification_deadline_at"] is not None

    # Intercept background dispatch so we inspect the post-retry reset before re-execution, then run real worker
    orig_worker = remediation_worker_mod.process_remediation_execution_closed_loop
    dispatched = []

    async def _capture_worker(worker_ctx, exec_id, org_id, db=None):
        dispatched.append((exec_id, org_id))
        return True

    monkeypatch.setattr(remediation_worker_mod, "process_remediation_execution_closed_loop", _capture_worker)

    retry_res = client.post(
        f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
        headers=headers,
        json={"reason": "Retry after fixing upstream pool"},
    )
    assert retry_res.status_code == 200
    body = retry_res.json()
    assert body["status"] == "PENDING"
    assert body["retry_count"] == 1
    assert body["current_step"] == 0
    assert body["health_verification_status"] is None
    assert body["health_score_post"] is None
    assert body["verification_started_at"] is None
    assert body["verification_deadline_at"] is None
    assert body["started_at"] is None
    assert body["completed_at"] is None
    assert body["last_error"] is None
    assert "[OPERATOR RETRY #1/3]" in (body["execution_logs"] or "")
    for step in body["step_details"]:
        assert step["status"] == "PENDING"
        assert "executed_at" not in step

    assert dispatched == [(ctx["exec"].id, str(ctx["org"].id))]
    db_session.refresh(ctx["inc"])
    assert ctx["inc"].status == "EXECUTING_REMEDIATION"

    # Aggregated endpoint matches reset retry state
    mid_state = client.get(f"/api/v1/remediation/execution/by-incident/{ctx['inc'].id}", headers=headers)
    assert mid_state.status_code == 200
    mid_json = mid_state.json()
    assert mid_json["status"] == "PENDING"
    assert mid_json["retry_count"] == 1
    assert mid_json["verification_deadline_at"] is None
    assert mid_json["health_verification_status"] is None
    assert mid_json["health_score_post"] is None

    # Audit log & SSE checks
    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == ctx["inc"].id).all()
    assert [a.event_type for a in audits] == ["REMEDIATION_EXECUTION_RETRIED"]
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert [e[0] for e in events] == [
        RootGuardEventType.REMEDIATION_EXECUTION_RETRIED,
        RootGuardEventType.INCIDENT_STATUS_CHANGED,
    ]

    # Run real worker: all 2 steps must re-execute from step 0 and open a fresh verification window
    _run(orig_worker({}, ctx["exec"].id, str(ctx["org"].id), db=db_session))
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "VERIFYING"
    assert ctx["exec"].current_step == 2
    assert ctx["exec"].verification_started_at is not None
    assert ctx["exec"].verification_deadline_at is not None
    assert ctx["exec"].health_verification_status == "PENDING"
    for step in ctx["exec"].step_details:
        assert step["status"] == "COMPLETED"
        assert "executed_at" in step

    # Insert fresh healthy telemetry inside the new window -> PASS -> RESOLVED
    ver_start = ctx["exec"].verification_started_at
    if ver_start.tzinfo is None:
        ver_start = ver_start.replace(tzinfo=timezone.utc)
    for idx in range(3):
        ev_ts = ver_start + timedelta(seconds=2 + idx)
        db_session.add(
            TelemetryEvent(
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
        )
    db_session.commit()

    decision = _run(
        RemediationExecutorService().evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=ver_start + timedelta(seconds=10),
        )
    )
    assert decision.finalized is True
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "SUCCESS"
    assert ctx["exec"].health_verification_status == "PASSED"
    assert ctx["inc"].status == "RESOLVED"


def test_retry_after_unverified_timeout_resets_state_cleanly(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    _spy_sse(monkeypatch)
    monkeypatch.setattr(
        remediation_worker_mod,
        "process_remediation_execution_closed_loop",
        lambda *_args, **_kwargs: asyncio.sleep(0, result=True),
    )
    ctx = _seed_retry_context(
        db_session,
        exec_status="FAILED",
        health_status="UNVERIFIED",
        health_score_post=None,
    )
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    res = client.post(
        f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
        headers=headers,
        json={"reason": "Retry UNVERIFIED timeout"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "PENDING"
    assert data["retry_count"] == 1
    assert data["current_step"] == 0
    assert data["health_verification_status"] is None
    assert data["verification_deadline_at"] is None
    assert all(s["status"] == "PENDING" for s in data["step_details"])

    db_session.refresh(ctx["inc"])
    assert ctx["inc"].status == "EXECUTING_REMEDIATION"


def test_retry_exhaustion_and_invalid_state_rejections(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    _spy_sse(monkeypatch)

    # 1. Retry exhaustion (retry_count == max_retries) -> 409 Conflict
    ctx_exhausted = _seed_retry_context(
        db_session,
        exec_status="FAILED_ROLLBACK",
        retry_count=3,
        max_retries=3,
    )
    res_exh = client.post(
        f"/api/v1/remediation/executions/{ctx_exhausted['exec'].id}/retry",
        headers={"Authorization": f"Bearer {ctx_exhausted['token']}"},
        json={},
    )
    assert res_exh.status_code == 409
    assert "exhausted" in res_exh.json()["detail"].lower()
    db_session.refresh(ctx_exhausted["exec"])
    assert ctx_exhausted["exec"].retry_count == 3
    assert ctx_exhausted["exec"].status == "FAILED_ROLLBACK"
    assert db_session.query(GovernanceAuditLog).count() == 0

    # 2. Invalid terminal / active states -> 400 Bad Request
    for non_retryable in ("SUCCESS", "VERIFYING", "EXECUTING", "PENDING"):
        ctx_bad = _seed_retry_context(db_session, exec_status=non_retryable, retry_count=0)
        res_bad = client.post(
            f"/api/v1/remediation/executions/{ctx_bad['exec'].id}/retry",
            headers={"Authorization": f"Bearer {ctx_bad['token']}"},
            json={},
        )
        assert res_bad.status_code == 400
        db_session.refresh(ctx_bad["exec"])
        assert ctx_bad["exec"].retry_count == 0
        assert ctx_bad["exec"].status == non_retryable


def test_retry_governance_and_tenant_isolation_enforced(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    _spy_sse(monkeypatch)

    # 1. PENDING or REJECTED governance -> 403
    for gov_status in ("PENDING", "REJECTED"):
        ctx = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK", gov_status=gov_status)
        res = client.post(
            f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
            headers={"Authorization": f"Bearer {ctx['token']}"},
            json={},
        )
        assert res.status_code == 403
        db_session.refresh(ctx["exec"])
        assert ctx["exec"].status == "FAILED_ROLLBACK"
        assert ctx["exec"].retry_count == 0

    # 2. Missing governance approval in tenant / cross-tenant -> 403 & 404
    ctx_a = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK")
    ctx_b = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK")
    res_cross = client.post(
        f"/api/v1/remediation/executions/{ctx_b['exec'].id}/retry",
        headers={"Authorization": f"Bearer {ctx_a['token']}"},
        json={},
    )
    assert res_cross.status_code == 404

    ctx_a["exec"].governance_request_id = ctx_b["gov"].id
    db_session.commit()
    res_foreign_gov = client.post(
        f"/api/v1/remediation/executions/{ctx_a['exec'].id}/retry",
        headers={"Authorization": f"Bearer {ctx_a['token']}"},
        json={},
    )
    assert res_foreign_gov.status_code == 403
    db_session.refresh(ctx_a["exec"])
    assert ctx_a["exec"].retry_count == 0


def test_retry_audit_failure_rolls_back_all_state_and_emits_no_sse(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    events = _spy_sse(monkeypatch)
    ctx = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK", health_status="FAILED")

    def _boom_audit(*_args, **_kwargs):
        raise RuntimeError("HMAC secret unavailable")

    monkeypatch.setattr(AuditChainService, "create_audit_entry", staticmethod(_boom_audit))

    with pytest.raises(RuntimeError, match="HMAC secret unavailable"):
        client.post(
            f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
            headers={"Authorization": f"Bearer {ctx['token']}"},
            json={"reason": "Should roll back"},
        )

    db_session.expire_all()
    rec = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.id == ctx["exec"].id).first()
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx["inc"].id).first()
    assert rec.status == "FAILED_ROLLBACK"
    assert rec.retry_count == 0
    assert rec.current_step == 2
    assert rec.health_verification_status == "FAILED"
    assert rec.health_score_post == 31.5
    assert rec.verification_deadline_at is not None
    assert inc.status == "ESCALATED_MANUAL_INTERVENTION"
    assert events == []


def test_retry_async_queue_unavailable_preflight_and_compensation(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    ctx = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK", health_status="FAILED")
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    # Case A: Queue unavailable during pre-flight -> 503 with ZERO DB mutations or audit logs
    async def _fail_ready(self):
        raise QueueUnavailableException("Redis unavailable")

    with monkeypatch.context() as mp:
        mp.setattr(TaskQueueService, "verify_queue_ready", _fail_ready)
        res_a = client.post(
            f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
            headers=headers,
            json={"reason": "Retry during outage"},
        )
    assert res_a.status_code == 503
    assert res_a.headers.get("retry-after") == "5"
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "FAILED_ROLLBACK"
    assert ctx["exec"].retry_count == 0
    assert ctx["exec"].current_step == 2
    assert ctx["inc"].status == "ESCALATED_MANUAL_INTERVENTION"
    assert db_session.query(GovernanceAuditLog).count() == 0
    assert events == []

    # Case B: Transient drop between pre-flight and enqueue -> compensates out of PENDING cleanly
    async def _ok_ready(self):
        return (None, 0, 1)

    async def _fail_enqueue(self, execution_id, organization_id, retry_count=0):
        raise QueueUnavailableException("ARQ connection dropped")

    with monkeypatch.context() as mp:
        mp.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
        mp.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fail_enqueue)
        res_b = client.post(
            f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
            headers=headers,
            json={"reason": "Retry enqueue drop"},
        )
    assert res_b.status_code == 503
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "FAILED_ROLLBACK"
    assert ctx["exec"].retry_count == 0
    assert ctx["inc"].status == "ESCALATED_MANUAL_INTERVENTION"
    audits_b = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == ctx["org"].id).all()
    assert [a.event_type for a in audits_b] == [
        "REMEDIATION_EXECUTION_RETRIED",
        "REMEDIATION_RETRY_ENQUEUE_FAILED",
    ]
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert events == []

    # Case C: Queue recovers -> enqueue receives retry_count=1 and commits retry cleanly
    enqueued_jobs = []

    class _FakePool:
        async def ping(self):
            return True

        async def llen(self, _q):
            return 0

        async def scan(self, cursor=0, match=None, count=100):
            return (0, [b"hb-1"])

        async def enqueue_job(self, fn_name, execution_id, org_id, _job_id=None):
            enqueued_jobs.append((fn_name, execution_id, org_id, _job_id))
            return object()

    fake_pool = _FakePool()

    async def _fake_get_pool(self):
        return fake_pool

    with monkeypatch.context() as mp:
        mp.setattr(TaskQueueService, "_get_pool", _fake_get_pool)
        res_c = client.post(
            f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
            headers=headers,
            json={"reason": "Queue recovered retry"},
        )
    assert res_c.status_code == 200
    assert res_c.json()["retry_count"] == 1
    assert enqueued_jobs == [
        (
            "process_remediation_execution_closed_loop",
            ctx["exec"].id,
            str(ctx["org"].id),
            f"rem-job-{ctx['exec'].id}-retry-1",
        )
    ]
    assert [e[0] for e in events] == [
        RootGuardEventType.REMEDIATION_EXECUTION_RETRIED,
        RootGuardEventType.INCIDENT_STATUS_CHANGED,
    ]


def test_retry_compensation_audit_failure_retains_pending_without_unaudited_reversion(
    client, db_session, monkeypatch
):
    """When REMEDIATION_RETRY_ENQUEUE_FAILED audit fails, never perform an unaudited state reversion."""
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    ctx = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK", health_status="FAILED")

    async def _ok_ready(self):
        return (None, 0, 1)

    async def _fail_enqueue(self, execution_id, organization_id, retry_count=0):
        raise QueueUnavailableException("ARQ connection dropped")

    orig_create_audit = AuditChainService.create_audit_entry

    def _fail_comp_audit(*args, **kwargs):
        if kwargs.get("event_type") == "REMEDIATION_RETRY_ENQUEUE_FAILED":
            raise RuntimeError("Audit storage down during compensation")
        return orig_create_audit(*args, **kwargs)

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fail_enqueue)
    monkeypatch.setattr(AuditChainService, "create_audit_entry", staticmethod(_fail_comp_audit))

    res = client.post(
        f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
        headers={"Authorization": f"Bearer {ctx['token']}"},
        json={"reason": "Comp audit failure test"},
    )
    assert res.status_code == 503
    assert "remains in pending state" in res.json()["detail"].lower()

    db_session.expire_all()
    rec = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.id == ctx["exec"].id).first()
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx["inc"].id).first()
    assert rec.status == "PENDING"
    assert rec.retry_count == 1
    assert inc.status == "EXECUTING_REMEDIATION"
    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == ctx["org"].id).all()
    assert [a.event_type for a in audits] == ["REMEDIATION_EXECUTION_RETRIED"]
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert events == []


def test_retry_compensation_skips_when_state_or_retry_count_changed(client, db_session, monkeypatch):
    """Conditional compensation never overwrites a newer execution status or retry_count."""
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    SessionFactory = sessionmaker(bind=db_session.get_bind(), autocommit=False, autoflush=False)

    # Case 1: Execution moved from PENDING -> EXECUTING concurrently before compensation runs
    ctx_status = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK", health_status="FAILED")

    async def _ok_ready(self):
        return (None, 0, 1)

    async def _advance_status_then_fail(self, execution_id, organization_id, retry_count=0):
        other_db = SessionFactory()
        try:
            other_rec = (
                other_db.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == execution_id)
                .first()
            )
            other_rec.status = "EXECUTING"
            other_db.commit()
        finally:
            other_db.close()
        raise QueueUnavailableException("Transient enqueue timeout")

    with monkeypatch.context() as mp:
        mp.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
        mp.setattr(TaskQueueService, "enqueue_remediation_execution_job", _advance_status_then_fail)
        res_status = client.post(
            f"/api/v1/remediation/executions/{ctx_status['exec'].id}/retry",
            headers={"Authorization": f"Bearer {ctx_status['token']}"},
            json={"reason": "Concurrent transition race"},
        )
    assert res_status.status_code == 503
    assert "already transitioned concurrently" in res_status.json()["detail"].lower()
    db_session.refresh(ctx_status["exec"])
    db_session.refresh(ctx_status["inc"])
    assert ctx_status["exec"].status == "EXECUTING"
    assert ctx_status["exec"].retry_count == 1
    assert ctx_status["inc"].status == "EXECUTING_REMEDIATION"
    audits_status = (
        db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == ctx_status["org"].id).all()
    )
    assert [a.event_type for a in audits_status] == ["REMEDIATION_EXECUTION_RETRIED"]
    assert AuditChainService.verify_organization_chain(db_session, ctx_status["org"].id).status == "VALID"
    assert events == []

    # Case 2: retry_count changed concurrently while still PENDING -> compensation skips reversion
    ctx_count = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK", health_status="FAILED")

    async def _advance_count_then_fail(self, execution_id, organization_id, retry_count=0):
        other_db = SessionFactory()
        try:
            other_rec = (
                other_db.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == execution_id)
                .first()
            )
            other_rec.retry_count = 2
            other_db.commit()
        finally:
            other_db.close()
        raise QueueUnavailableException("Transient enqueue timeout")

    with monkeypatch.context() as mp:
        mp.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
        mp.setattr(TaskQueueService, "enqueue_remediation_execution_job", _advance_count_then_fail)
        res_count = client.post(
            f"/api/v1/remediation/executions/{ctx_count['exec'].id}/retry",
            headers={"Authorization": f"Bearer {ctx_count['token']}"},
            json={"reason": "Concurrent retry_count race"},
        )
    assert res_count.status_code == 503
    assert "already transitioned concurrently" in res_count.json()["detail"].lower()
    db_session.refresh(ctx_count["exec"])
    assert ctx_count["exec"].status == "PENDING"
    assert ctx_count["exec"].retry_count == 2
    audits_count = (
        db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == ctx_count["org"].id).all()
    )
    assert [a.event_type for a in audits_count] == ["REMEDIATION_EXECUTION_RETRIED"]
    assert AuditChainService.verify_organization_chain(db_session, ctx_count["org"].id).status == "VALID"
    assert events == []


def test_consecutive_multi_retry_preserves_logs_and_advances_arq_job_ids(client, db_session, monkeypatch):
    """Consecutive retries advance retry_count/ARQ job IDs, preserve prior logs, and re-execute all steps."""
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    ctx = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK", health_status="FAILED", max_retries=3)
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    enqueued_jobs = []

    class _FakePool:
        async def ping(self):
            return True

        async def llen(self, _q):
            return 0

        async def scan(self, cursor=0, match=None, count=100):
            return (0, [b"hb-1"])

        async def enqueue_job(self, fn_name, execution_id, org_id, _job_id=None):
            enqueued_jobs.append((fn_name, execution_id, org_id, _job_id))
            return object()

    fake_pool = _FakePool()

    async def _fake_get_pool(self):
        return fake_pool

    monkeypatch.setattr(TaskQueueService, "_get_pool", _fake_get_pool)

    # Retry #1 -> PENDING with retry_count=1 and ARQ job -retry-1
    r1 = client.post(
        f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
        headers=headers,
        json={"reason": "First retry"},
    )
    assert r1.status_code == 200
    assert r1.json()["retry_count"] == 1
    assert enqueued_jobs[-1][3] == f"rem-job-{ctx['exec'].id}-retry-1"

    # Worker runs Retry #1 -> VERIFYING -> simulate degraded verification failure -> FAILED_ROLLBACK
    _run(
        remediation_worker_mod.process_remediation_execution_closed_loop(
            {}, ctx["exec"].id, str(ctx["org"].id), db=db_session
        )
    )
    db_session.refresh(ctx["exec"])
    ver_start = ctx["exec"].verification_started_at
    if ver_start.tzinfo is None:
        ver_start = ver_start.replace(tzinfo=timezone.utc)
    for idx in range(3):
        ev_ts = ver_start + timedelta(seconds=2 + idx)
        db_session.add(
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["src"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="latency",
                latency_ms=2500.0,
                status_code=500,
                error_count=1,
                request_count=1,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=ev_ts,
                created_at=ev_ts,
            )
        )
    db_session.commit()

    fail_dec = _run(
        RemediationExecutorService().evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=ver_start + timedelta(seconds=10),
        )
    )
    assert fail_dec.finalized is True
    db_session.refresh(ctx["exec"])
    assert ctx["exec"].status == "FAILED_ROLLBACK"
    assert ctx["exec"].current_step == 2

    # Retry #2 -> PENDING with retry_count=2, ARQ job -retry-2, and intact logs from prior attempts
    r2 = client.post(
        f"/api/v1/remediation/executions/{ctx['exec'].id}/retry",
        headers=headers,
        json={"reason": "Second retry"},
    )
    assert r2.status_code == 200
    r2_json = r2.json()
    assert r2_json["retry_count"] == 2
    assert r2_json["current_step"] == 0
    assert r2_json["health_verification_status"] is None
    assert r2_json["verification_deadline_at"] is None
    assert enqueued_jobs[-1][3] == f"rem-job-{ctx['exec'].id}-retry-2"
    logs = r2_json["execution_logs"] or ""
    assert "[initial attempt] failed" in logs
    assert "[OPERATOR RETRY #1/3]" in logs
    assert "[SIMULATED STEP 1/2]" in logs
    assert "[HEALTH VERIFICATION FAILED]" in logs
    assert "[OPERATOR RETRY #2/3]" in logs

    audits = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == ctx["org"].id)
        .order_by(GovernanceAuditLog.chain_sequence.asc())
        .all()
    )
    assert [a.event_type for a in audits] == [
        "REMEDIATION_EXECUTION_RETRIED",
        "REMEDIATION_EXECUTION_STARTED",
        "REMEDIATION_HEALTH_VERIFICATION_FAILED",
        "REMEDIATION_EXECUTION_RETRIED",
    ]
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert len(events) >= 4


def test_concurrent_retry_sqlite_single_winner(db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    events = _spy_sse(monkeypatch)
    dispatched = []

    async def _capture_worker(worker_ctx, exec_id, org_id, db=None):
        dispatched.append(exec_id)
        return True

    monkeypatch.setattr(remediation_worker_mod, "process_remediation_execution_closed_loop", _capture_worker)
    ctx = _seed_retry_context(db_session, exec_status="FAILED_ROLLBACK")
    SessionFactory = sessionmaker(bind=db_session.get_bind(), autocommit=False, autoflush=False)

    async def _invoke(idx: int):
        sess = SessionFactory()
        try:
            u = sess.query(User).filter(User.id == ctx["user"].id).first()
            return await remediation_api.retry_remediation_execution(
                execution_id=ctx["exec"].id,
                req=RemediationRetryRequest(reason=f"Concurrent retry #{idx}"),
                current_user=u,
                db=sess,
            )
        finally:
            sess.close()

    async def _race():
        return await asyncio.gather(_invoke(1), _invoke(2), return_exceptions=True)

    results = _run(_race())
    successes = [r for r in results if not isinstance(r, Exception)]
    failures = [r for r in results if isinstance(r, HTTPException)]
    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0].status_code in (400, 409)
    assert len(dispatched) == 1
    assert len(events) == 2


def test_postgres_concurrent_retry_single_winner(monkeypatch):
    """Real PostgreSQL row-locking concurrency test racing two concurrent retry HTTP handlers."""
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

    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    events = _spy_sse(monkeypatch)
    dispatched = []
    dispatched_lock = threading.Lock()

    async def _capture_worker(worker_ctx, exec_id, org_id, db=None):
        with dispatched_lock:
            dispatched.append(exec_id)
        return True

    monkeypatch.setattr(remediation_worker_mod, "process_remediation_execution_closed_loop", _capture_worker)

    pg_engine = create_engine(pg_url, pool_size=5, max_overflow=5)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    setup_db = PgSession()
    org_id = user_id = role_id = proj_id = env_id = svc_id = src_id = inc_id = gov_id = exec_id = None
    try:
        try:
            ctx = _seed_retry_context(setup_db, exec_status="FAILED_ROLLBACK", health_status="FAILED")
            org_id = ctx["org"].id
            user_id = ctx["user"].id
            role_id = ctx["role"].id
            proj_id = ctx["proj"].id
            env_id = ctx["env"].id
            svc_id = ctx["svc"].id
            src_id = ctx["src"].id
            inc_id = ctx["inc"].id
            gov_id = ctx["gov"].id
            exec_id = ctx["exec"].id
        finally:
            setup_db.close()

        barrier = threading.Barrier(2)
        successes = []
        http_errors = []
        unexpected_errors = []
        lock = threading.Lock()

        def _worker(idx: int):
            sess = PgSession()
            try:
                u = sess.query(User).filter(User.id == user_id).first()
                barrier.wait(timeout=10)
                resp = asyncio.run(
                    remediation_api.retry_remediation_execution(
                        execution_id=exec_id,
                        req=RemediationRetryRequest(reason=f"PG concurrent retry #{idx}"),
                        current_user=u,
                        db=sess,
                    )
                )
                with lock:
                    successes.append(resp)
            except HTTPException as exc:
                with lock:
                    http_errors.append(exc)
            except Exception as exc:
                with lock:
                    unexpected_errors.append(exc)
            finally:
                sess.close()

        t1 = threading.Thread(target=_worker, args=(1,))
        t2 = threading.Thread(target=_worker, args=(2,))
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)

        assert not t1.is_alive() and not t2.is_alive()
        assert unexpected_errors == []
        assert len(successes) == 1
        assert len(http_errors) == 1
        assert http_errors[0].status_code in (400, 409)
        assert successes[0].status == "PENDING"
        assert successes[0].retry_count == 1
        assert len(dispatched) == 1
        assert len(events) == 2

        verify_db = PgSession()
        try:
            final_exec = (
                verify_db.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == exec_id)
                .first()
            )
            audits = (
                verify_db.query(GovernanceAuditLog)
                .filter(GovernanceAuditLog.organization_id == org_id)
                .all()
            )
            assert final_exec is not None and final_exec.status == "PENDING"
            assert final_exec.retry_count == 1
            assert final_exec.current_step == 0
            assert len(audits) == 1
            assert audits[0].event_type == "REMEDIATION_EXECUTION_RETRIED"
            assert AuditChainService.verify_organization_chain(verify_db, org_id).status == "VALID"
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
            if user_id:
                cleanup_db.query(OrganizationMember).filter(OrganizationMember.user_id == user_id).delete()
                cleanup_db.query(User).filter(User.id == user_id).delete()
            if role_id:
                cleanup_db.query(Role).filter(Role.id == role_id).delete()
            if svc_id:
                cleanup_db.query(Service).filter(Service.id == svc_id).delete()
            if env_id:
                cleanup_db.query(Environment).filter(Environment.id == env_id).delete()
            if proj_id:
                cleanup_db.query(Project).filter(Project.id == proj_id).delete()
            if src_id:
                cleanup_db.query(TelemetrySource).filter(TelemetrySource.id == src_id).delete()
            if org_id:
                cleanup_db.query(Organization).filter(Organization.id == org_id).delete()
            cleanup_db.commit()
        finally:
            cleanup_db.close()
            pg_engine.dispose()
