"""Stage 1A.2.5-A regression tests for governance decision enqueue hardening."""

import asyncio
from datetime import datetime, timezone
import os
import threading
import uuid

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1 import governance as governance_api
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.incident import IncidentRecord
from app.models.project_management import Environment, Project, Service
from app.models.remediation import RemediationExecutionRecord
from app.schemas.events import RootGuardEventType
from app.schemas.governance import GovernanceDecisionRequest
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import DistributedEventBroker
from app.services.task_queue import QueueUnavailableException, TaskQueueService


def _spy_sse(monkeypatch):
    events = []
    lock = threading.Lock()

    async def _fake_publish(self, envelope):
        with lock:
            events.append((envelope.eventType, envelope.payload))
            return f"stream-{len(events)}"

    monkeypatch.setattr(DistributedEventBroker, "publish_event", _fake_publish)
    return events


def _seed_governance_context(
    db_session,
    *,
    role_code: str = "sre_manager",
    role_name: str = "SRE Manager",
    sign_off_level: str = "SRE_MANAGER",
    gov_status: str = "PENDING_APPROVAL",
    inc_status: str = "AWAITING_APPROVAL",
    is_superuser: bool = False,
    create_incident: bool = True,
):
    org = Organization(name="Gov Enqueue Org", slug=f"gov-enq-{uuid.uuid4().hex[:6]}")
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
        email=f"gov-op-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password=get_password_hash("StrongTestPass!2026"),
        full_name="Governance Operator",
        is_active=True,
        is_superuser=is_superuser,
    )
    role = Role(name=role_name, code=role_code, organization_id=org.id)
    db_session.add_all([user, role])
    db_session.flush()
    db_session.add(OrganizationMember(organization_id=org.id, user_id=user.id, role_id=role.id))

    inc_id = f"INC-{uuid.uuid4().hex[:6].upper()}"
    inc = None
    if create_incident:
        inc = IncidentRecord(
            id=inc_id,
            organization_id=org.id,
            service_id=svc.id,
            service_name=svc.name,
            title="Gateway Latency Spike",
            severity="HIGH",
            status=inc_status,
            created_at=datetime.now(timezone.utc),
        )
        db_session.add(inc)

    gov = GovernanceApprovalRequest(
        id=f"REQ-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc_id,
        service_name=svc.name,
        remediation_plan_id=f"PLAN-{uuid.uuid4().hex[:4].upper()}",
        action_title="Scale Pool & Recycle Workers",
        risk_level="HIGH",
        sign_off_level=sign_off_level,
        status=gov_status,
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(gov)
    db_session.commit()

    return {
        "org": org,
        "proj": proj,
        "env": env,
        "svc": svc,
        "user": user,
        "role": role,
        "inc": inc,
        "gov": gov,
        "token": create_access_token(user.id),
    }


def test_async_approve_enqueues_single_execution_writes_audit_and_emits_sse(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    enqueued = []
    ready_calls = []

    async def _fake_ready(self):
        ready_calls.append(True)

    async def _fake_enqueue(self, execution_id, organization_id, retry_count=0):
        enqueued.append((execution_id, organization_id, retry_count))
        return f"rem-exec:{execution_id}:{retry_count}"

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _fake_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fake_enqueue)

    ctx = _seed_governance_context(db_session)
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    resp = client.post(
        f"/api/v1/governance/requests/{ctx['gov'].id}/decision",
        headers=headers,
        json={
            "decision": "APPROVE",
            "reviewer": ctx["user"].email,
            "justification": "Safe to recycle workers",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "APPROVED"
    assert body["reviewer"] == ctx["user"].email

    expected_exec_id = f"REM-EXEC-{ctx['inc'].id.replace('INC-', '')}"
    assert len(ready_calls) == 1
    assert enqueued == [(expected_exec_id, ctx["org"].id, 0)]

    exec_rec = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.id == expected_exec_id)
        .first()
    )
    assert exec_rec is not None
    assert exec_rec.status == "PENDING"
    assert exec_rec.organization_id == ctx["org"].id
    assert exec_rec.governance_request_id == ctx["gov"].id

    db_session.refresh(ctx["inc"])
    assert ctx["inc"].status == "EXECUTING_REMEDIATION"

    audits = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == ctx["org"].id)
        .all()
    )
    assert len(audits) == 1
    assert audits[0].event_type == "DECISION_APPROVED"
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"

    assert [e[0] for e in events] == [
        RootGuardEventType.GOVERNANCE_DECISION_SUBMITTED,
        RootGuardEventType.GOVERNANCE_AUDIT_LOG_APPENDED,
        RootGuardEventType.INCIDENT_STATUS_CHANGED,
    ]


def test_concurrent_duplicate_approvals_serialize_idempotently(db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    enqueued = []
    ready_entered = 0
    both_entered = asyncio.Event()

    async def _fake_ready(self):
        nonlocal ready_entered
        ready_entered += 1
        if ready_entered >= 2:
            both_entered.set()
        await asyncio.wait_for(both_entered.wait(), timeout=2.0)

    async def _fake_enqueue(self, execution_id, organization_id, retry_count=0):
        enqueued.append((execution_id, organization_id, retry_count))
        return f"rem-exec:{execution_id}:{retry_count}"

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _fake_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fake_enqueue)

    ctx = _seed_governance_context(db_session)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind())

    async def _invoke(idx: int):
        s = SessionLocal()
        try:
            u = s.query(User).filter(User.id == ctx["user"].id).first()
            assert u is not None and u.memberships
            return await governance_api.submit_governance_decision(
                request_id=ctx["gov"].id,
                req=GovernanceDecisionRequest(decision="APPROVE", justification=f"Race #{idx}"),
                current_user=u,
                db=s,
            )
        finally:
            s.close()

    async def _race():
        return await asyncio.gather(_invoke(1), _invoke(2))

    res1, res2 = asyncio.run(_race())
    assert res1.status == "APPROVED"
    assert res2.status == "APPROVED"
    assert len(enqueued) == 1
    assert len(events) == 3

    executions = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id == ctx["org"].id)
        .all()
    )
    assert len(executions) == 1

    audits = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == ctx["org"].id)
        .all()
    )
    assert len(audits) == 1
    assert audits[0].event_type == "DECISION_APPROVED"
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"


def test_concurrent_approve_and_reject_produce_single_consistent_winner(db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    enqueued = []

    async def _fake_ready(self):
        await asyncio.sleep(0)

    async def _fake_enqueue(self, execution_id, organization_id, retry_count=0):
        enqueued.append((execution_id, organization_id, retry_count))
        return f"rem-exec:{execution_id}:{retry_count}"

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _fake_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fake_enqueue)

    ctx = _seed_governance_context(db_session)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind())

    async def _invoke(decision: str):
        s = SessionLocal()
        try:
            u = s.query(User).filter(User.id == ctx["user"].id).first()
            assert u is not None and u.memberships
            return await governance_api.submit_governance_decision(
                request_id=ctx["gov"].id,
                req=GovernanceDecisionRequest(decision=decision, justification=f"Race {decision}"),
                current_user=u,
                db=s,
            )
        finally:
            s.close()

    async def _race():
        return await asyncio.gather(_invoke("APPROVE"), _invoke("REJECT"))

    r_approve, r_reject = asyncio.run(_race())
    assert r_approve.status == r_reject.status
    assert r_approve.status in ("APPROVED", "REJECTED")

    db_session.expire_all()
    gov = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == ctx["gov"].id).first()
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx["inc"].id).first()
    executions = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id == ctx["org"].id)
        .all()
    )
    audits = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == ctx["org"].id)
        .all()
    )
    assert len(audits) == 1
    assert len(events) == 3
    if gov.status == "APPROVED":
        assert len(enqueued) == 1
        assert len(executions) == 1
        assert inc.status == "EXECUTING_REMEDIATION"
        assert audits[0].event_type == "DECISION_APPROVED"
    else:
        assert enqueued == []
        assert executions == []
        assert inc.status == "ESCALATED_MANUAL_INTERVENTION"
        assert audits[0].event_type == "DECISION_REJECTED"


def test_async_approve_queue_preflight_failure_fails_closed_cleanly_and_allows_retry(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    enqueue_calls = []

    async def _down_ready(self):
        raise QueueUnavailableException("Redis unavailable during preflight")

    async def _track_enqueue(self, execution_id, organization_id, retry_count=0):
        enqueue_calls.append(execution_id)
        return f"rem-exec:{execution_id}:{retry_count}"

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _down_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _track_enqueue)

    ctx = _seed_governance_context(db_session)
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    fail_resp = client.post(
        f"/api/v1/governance/requests/{ctx['gov'].id}/decision",
        headers=headers,
        json={"decision": "APPROVE", "justification": "Attempt when Redis down"},
    )
    assert fail_resp.status_code == 503
    assert fail_resp.headers.get("retry-after") == "5"
    assert enqueue_calls == []
    assert events == []

    db_session.expire_all()
    gov = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == ctx["gov"].id).first()
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx["inc"].id).first()
    execs = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id == ctx["org"].id)
        .all()
    )
    audits = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == ctx["org"].id)
        .all()
    )
    assert gov.status == "PENDING_APPROVAL"
    assert inc.status == "AWAITING_APPROVAL"
    assert execs == []
    assert audits == []

    # Queue recovers -> same approval succeeds cleanly
    async def _ok_ready(self):
        return None

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    ok_resp = client.post(
        f"/api/v1/governance/requests/{ctx['gov'].id}/decision",
        headers=headers,
        json={"decision": "APPROVE", "justification": "Retry after Redis recovery"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "APPROVED"
    assert len(enqueue_calls) == 1
    assert len(events) == 3


def test_post_commit_enqueue_failure_compensates_cleanly_and_subsequent_approve_recovers(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)

    async def _ok_ready(self):
        return None

    async def _fail_enqueue(self, execution_id, organization_id, retry_count=0):
        raise QueueUnavailableException("Redis socket reset mid-enqueue")

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fail_enqueue)

    ctx = _seed_governance_context(db_session)
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    resp = client.post(
        f"/api/v1/governance/requests/{ctx['gov'].id}/decision",
        headers=headers,
        json={"decision": "APPROVE", "justification": "Should compensate on enqueue drop"},
    )
    assert resp.status_code == 503
    assert resp.headers.get("retry-after") == "5"
    assert "reverted to 'PENDING_APPROVAL'" in resp.json()["detail"]
    assert "marked FAILED" in resp.json()["detail"]
    assert events == []

    db_session.expire_all()
    gov = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == ctx["gov"].id).first()
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx["inc"].id).first()
    execs = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id == ctx["org"].id)
        .all()
    )
    audits = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == ctx["org"].id)
        .order_by(GovernanceAuditLog.chain_sequence.asc())
        .all()
    )
    assert gov.status == "PENDING_APPROVAL"
    assert gov.reviewer is None
    assert gov.justification is None
    assert inc.status == "AWAITING_APPROVAL"
    assert len(execs) == 1
    assert execs[0].status == "FAILED"
    assert execs[0].started_at is None
    assert execs[0].current_step == 0
    assert (execs[0].last_error or "").startswith("Approval enqueue unavailable:")
    assert [a.event_type for a in audits] == [
        "DECISION_APPROVED",
        "REMEDIATION_APPROVAL_ENQUEUE_FAILED",
    ]
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"

    # Queue recovers -> re-submitting APPROVE re-activates the failed unstarted execution and enqueues once
    enqueued = []

    async def _ok_enqueue(self, execution_id, organization_id, retry_count=0):
        enqueued.append((execution_id, organization_id, retry_count))
        return f"rem-exec:{execution_id}:{retry_count}"

    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _ok_enqueue)
    retry_resp = client.post(
        f"/api/v1/governance/requests/{ctx['gov'].id}/decision",
        headers=headers,
        json={"decision": "APPROVE", "justification": "Queue recovered"},
    )
    assert retry_resp.status_code == 200
    assert retry_resp.json()["status"] == "APPROVED"
    assert enqueued == [(execs[0].id, ctx["org"].id, 0)]
    assert len(events) == 3

    db_session.expire_all()
    recovered = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.id == execs[0].id)
        .first()
    )
    assert recovered.status == "PENDING"
    assert recovered.last_error is None
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"


def test_compensation_skips_when_state_already_changed_concurrently(db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind())
    ctx = _seed_governance_context(db_session)

    async def _ok_ready(self):
        return None

    async def _concurrent_transition_then_fail(self, execution_id, organization_id, retry_count=0):
        # Simulate another worker claiming and starting execution before enqueue exception is handled
        other = SessionLocal()
        try:
            rec = (
                other.query(RemediationExecutionRecord)
                .filter(RemediationExecutionRecord.id == execution_id)
                .first()
            )
            rec.status = "EXECUTING"
            rec.started_at = datetime.now(timezone.utc)
            other.commit()
        finally:
            other.close()
        raise QueueUnavailableException("Transient connection drop after another consumer picked it up")

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _concurrent_transition_then_fail)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
            governance_api.submit_governance_decision(
                request_id=ctx["gov"].id,
                req=GovernanceDecisionRequest(decision="APPROVE", justification="Race during enqueue"),
                current_user=ctx["user"],
                db=db_session,
            )
        )

    assert exc_info.value.status_code == 503
    assert "already transitioned concurrently" in exc_info.value.detail
    assert events == []

    db_session.expire_all()
    gov = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == ctx["gov"].id).first()
    exec_rec = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.governance_request_id == ctx["gov"].id)
        .first()
    )
    assert gov.status == "APPROVED"
    assert exec_rec.status == "EXECUTING"


def test_compensation_audit_failure_rolls_back_without_unaudited_reversion(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    orig_create_audit = AuditChainService.create_audit_entry
    calls = {"count": 0}

    def _fail_on_comp_audit(*args, **kwargs):
        calls["count"] += 1
        if kwargs.get("event_type") == "REMEDIATION_APPROVAL_ENQUEUE_FAILED":
            raise RuntimeError("Simulated audit chain failure during compensation")
        return orig_create_audit(*args, **kwargs)

    async def _ok_ready(self):
        return None

    async def _fail_enqueue(self, execution_id, organization_id, retry_count=0):
        raise QueueUnavailableException("Queue unavailable")

    monkeypatch.setattr(AuditChainService, "create_audit_entry", _fail_on_comp_audit)
    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fail_enqueue)

    ctx = _seed_governance_context(db_session)
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    resp = client.post(
        f"/api/v1/governance/requests/{ctx['gov'].id}/decision",
        headers=headers,
        json={"decision": "APPROVE", "justification": "Comp audit fails"},
    )
    assert resp.status_code == 503
    assert "Compensation could not be audited and was rolled back" in resp.json()["detail"]
    assert "remains in PENDING state" in resp.json()["detail"]
    assert events == []
    assert calls["count"] == 2

    db_session.expire_all()
    gov = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == ctx["gov"].id).first()
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx["inc"].id).first()
    exec_rec = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.governance_request_id == ctx["gov"].id)
        .first()
    )
    audits = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == ctx["org"].id)
        .all()
    )
    # Unaudited reversion did NOT happen
    assert gov.status == "APPROVED"
    assert inc.status == "EXECUTING_REMEDIATION"
    assert exec_rec.status == "PENDING"
    assert [a.event_type for a in audits] == ["DECISION_APPROVED"]
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"


def test_primary_audit_failure_rolls_back_all_mutations_and_emits_no_sse(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    enqueue_calls = []

    async def _ok_ready(self):
        return None

    async def _track_enqueue(self, execution_id, organization_id, retry_count=0):
        enqueue_calls.append(execution_id)
        return "unused"

    def _boom_audit(*args, **kwargs):
        raise RuntimeError("Audit DB error")

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _track_enqueue)
    monkeypatch.setattr(AuditChainService, "create_audit_entry", _boom_audit)

    ctx = _seed_governance_context(db_session)
    headers = {"Authorization": f"Bearer {ctx['token']}"}

    with pytest.raises(RuntimeError, match="Audit DB error"):
        client.post(
            f"/api/v1/governance/requests/{ctx['gov'].id}/decision",
            headers=headers,
            json={"decision": "APPROVE", "justification": "Primary audit fails"},
        )

    assert enqueue_calls == []
    assert events == []

    db_session.expire_all()
    gov = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == ctx["gov"].id).first()
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx["inc"].id).first()
    execs = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id == ctx["org"].id)
        .all()
    )
    assert gov.status == "PENDING_APPROVAL"
    assert inc.status == "AWAITING_APPROVAL"
    assert execs == []


def test_workerless_approve_and_reject_behavior_preserved(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", False)
    events = _spy_sse(monkeypatch)
    dispatched = []

    async def _capture_local_worker(worker_ctx, exec_id, org_id, db=None):
        dispatched.append((exec_id, org_id))
        return True

    monkeypatch.setattr(governance_api, "process_remediation_execution_closed_loop", _capture_local_worker)

    # Approve path
    ctx_app = _seed_governance_context(db_session)
    resp_app = client.post(
        f"/api/v1/governance/requests/{ctx_app['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx_app['token']}"},
        json={"decision": "APPROVE", "justification": "Local workerless dispatch"},
    )
    assert resp_app.status_code == 200
    assert resp_app.json()["status"] == "APPROVED"
    expected_exec_id = f"REM-EXEC-{ctx_app['inc'].id.replace('INC-', '')}"
    assert dispatched == [(expected_exec_id, str(ctx_app["org"].id))]
    assert len(events) == 3

    # Reject path
    ctx_rej = _seed_governance_context(db_session)
    resp_rej = client.post(
        f"/api/v1/governance/requests/{ctx_rej['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx_rej['token']}"},
        json={"decision": "REJECT", "justification": "Risk too high"},
    )
    assert resp_rej.status_code == 200
    assert resp_rej.json()["status"] == "REJECTED"
    assert len(dispatched) == 1  # Unchanged by REJECT
    db_session.refresh(ctx_rej["inc"])
    assert ctx_rej["inc"].status == "ESCALATED_MANUAL_INTERVENTION"
    rej_execs = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id == ctx_rej["org"].id)
        .all()
    )
    assert rej_execs == []


def test_governance_authorization_and_tenant_isolation_preserved(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    _spy_sse(monkeypatch)

    async def _ok_ready(self):
        return None

    async def _fail_if_called(*args, **kwargs):
        raise AssertionError("Queue must not be touched for unauthorized or cross-tenant calls")

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fail_if_called)

    # 1. DUAL_PERSON blocked even for superuser
    ctx_dual = _seed_governance_context(db_session, sign_off_level="DUAL_PERSON", is_superuser=True)
    r_dual = client.post(
        f"/api/v1/governance/requests/{ctx_dual['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx_dual['token']}"},
        json={"decision": "APPROVE", "justification": "Bypass test"},
    )
    assert r_dual.status_code == 403

    # 2. AUTOMATED blocked
    ctx_auto = _seed_governance_context(db_session, sign_off_level="AUTOMATED")
    r_auto = client.post(
        f"/api/v1/governance/requests/{ctx_auto['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx_auto['token']}"},
        json={"decision": "APPROVE", "justification": "Auto test"},
    )
    assert r_auto.status_code == 403

    # 3. demo_viewer blocked
    ctx_demo = _seed_governance_context(db_session, role_code="demo_viewer", role_name="Demo Viewer")
    r_demo = client.post(
        f"/api/v1/governance/requests/{ctx_demo['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx_demo['token']}"},
        json={"decision": "APPROVE", "justification": "Demo test"},
    )
    assert r_demo.status_code == 403

    # 4. Insufficient role blocked
    ctx_low = _seed_governance_context(
        db_session, role_code="viewer", role_name="Viewer", sign_off_level="EXECUTIVE"
    )
    r_low = client.post(
        f"/api/v1/governance/requests/{ctx_low['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx_low['token']}"},
        json={"decision": "APPROVE", "justification": "Low privilege"},
    )
    assert r_low.status_code == 403

    # 5. Cross-tenant caller receives 404
    ctx_foreign = _seed_governance_context(db_session, role_code="owner", role_name="Owner")
    r_cross = client.post(
        f"/api/v1/governance/requests/{ctx_auto['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx_foreign['token']}"},
        json={"decision": "APPROVE", "justification": "Cross-tenant access"},
    )
    assert r_cross.status_code == 404


def test_foreign_collision_suffixed_execution_recovers_on_reapproval(client, db_session, monkeypatch):
    """Cross-tenant exec_id collision creates a suffixed execution and re-activates it safely on re-approval."""
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)

    ctx_a = _seed_governance_context(db_session)
    ctx_b = _seed_governance_context(db_session)
    ctx_b["gov"].id = f"REQ-APP-B{uuid.uuid4().hex[:5].upper()}"
    db_session.commit()

    colliding_base_id = f"REM-EXEC-{ctx_b['inc'].id.replace('INC-', '')}"
    expected_suffixed_id = f"{colliding_base_id}-{ctx_b['gov'].id.replace('REQ-APP-', '')[:6]}"

    # Tenant A already owns the unsuffixed primary execution ID
    exec_a = RemediationExecutionRecord(
        id=colliding_base_id,
        organization_id=ctx_a["org"].id,
        incident_id=ctx_a["inc"].id,
        remediation_plan_id=ctx_a["gov"].remediation_plan_id,
        governance_request_id=ctx_a["gov"].id,
        status="SUCCESS",
        current_step=3,
        total_steps=3,
        last_error=None,
        retry_count=0,
    )
    db_session.add(exec_a)
    db_session.commit()

    async def _ok_ready(self):
        return None

    async def _fail_enqueue(self, execution_id, organization_id, retry_count=0):
        raise QueueUnavailableException("Transient enqueue outage")

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _fail_enqueue)

    headers_b = {"Authorization": f"Bearer {ctx_b['token']}"}
    first_resp = client.post(
        f"/api/v1/governance/requests/{ctx_b['gov'].id}/decision",
        headers=headers_b,
        json={"decision": "APPROVE", "justification": "Initial approval during outage"},
    )
    assert first_resp.status_code == 503
    assert expected_suffixed_id in first_resp.json()["detail"]
    assert events == []

    db_session.expire_all()
    gov_b = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.id == ctx_b["gov"].id).first()
    inc_b = db_session.query(IncidentRecord).filter(IncidentRecord.id == ctx_b["inc"].id).first()
    execs_b = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id == ctx_b["org"].id)
        .all()
    )
    assert gov_b.status == "PENDING_APPROVAL"
    assert inc_b.status == "AWAITING_APPROVAL"
    assert len(execs_b) == 1
    assert execs_b[0].id == expected_suffixed_id
    assert execs_b[0].status == "FAILED"
    assert execs_b[0].started_at is None
    assert execs_b[0].current_step == 0
    assert (execs_b[0].last_error or "").startswith("Approval enqueue unavailable:")

    # Queue recovers -> Tenant B re-approves; existing suffixed record must be reactivated, not duplicated
    enqueued = []

    async def _ok_enqueue(self, execution_id, organization_id, retry_count=0):
        enqueued.append((execution_id, organization_id, retry_count))
        return True

    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _ok_enqueue)
    second_resp = client.post(
        f"/api/v1/governance/requests/{ctx_b['gov'].id}/decision",
        headers=headers_b,
        json={"decision": "APPROVE", "justification": "Re-approve after queue recovery"},
    )
    assert second_resp.status_code == 200
    assert second_resp.json()["status"] == "APPROVED"
    assert enqueued == [(expected_suffixed_id, ctx_b["org"].id, 0)]
    assert len(events) == 3

    db_session.expire_all()
    execs_b_after = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.organization_id == ctx_b["org"].id)
        .all()
    )
    exec_a_after = (
        db_session.query(RemediationExecutionRecord)
        .filter(RemediationExecutionRecord.id == colliding_base_id)
        .first()
    )
    audits_b = (
        db_session.query(GovernanceAuditLog)
        .filter(GovernanceAuditLog.organization_id == ctx_b["org"].id)
        .order_by(GovernanceAuditLog.chain_sequence.asc())
        .all()
    )
    assert len(execs_b_after) == 1
    assert execs_b_after[0].id == expected_suffixed_id
    assert execs_b_after[0].status == "PENDING"
    assert execs_b_after[0].last_error is None
    assert exec_a_after is not None
    assert exec_a_after.organization_id == ctx_a["org"].id
    assert exec_a_after.status == "SUCCESS"
    assert exec_a_after.current_step == 3
    assert [a.event_type for a in audits_b] == [
        "DECISION_APPROVED",
        "REMEDIATION_APPROVAL_ENQUEUE_FAILED",
        "DECISION_APPROVED",
    ]
    assert AuditChainService.verify_organization_chain(db_session, ctx_b["org"].id).status == "VALID"


def test_async_dispatch_forwards_nonzero_retry_count_and_formats_retry_arq_job_id(client, db_session, monkeypatch):
    """Verify submit_governance_decision forwards retry_count and TaskQueueService produces retry-suffixed ARQ job IDs."""
    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    _spy_sse(monkeypatch)
    captured_job_ids = []

    class _FakePool:
        async def ping(self):
            return True

        async def llen(self, _queue):
            return 0

        async def scan(self, cursor=0, match=None, count=100):
            return (0, [b"worker-1"])

        async def enqueue_job(self, fn_name, execution_id, org_id, _job_id=None):
            captured_job_ids.append((fn_name, execution_id, org_id, _job_id))
            return object()

    fake_pool = _FakePool()

    async def _fake_get_pool(self):
        return fake_pool

    monkeypatch.setattr(TaskQueueService, "_get_pool", _fake_get_pool)

    # First-attempt approval dispatch keeps default rem-job-{exec_id} format (retry_count=0)
    ctx0 = _seed_governance_context(db_session)
    r0 = client.post(
        f"/api/v1/governance/requests/{ctx0['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx0['token']}"},
        json={"decision": "APPROVE", "justification": "First-attempt job ID format"},
    )
    assert r0.status_code == 200
    exec_id_0 = f"REM-EXEC-{ctx0['inc'].id.replace('INC-', '')}"
    assert captured_job_ids[-1] == (
        "process_remediation_execution_closed_loop",
        exec_id_0,
        str(ctx0["org"].id),
        f"rem-job-{exec_id_0}",
    )

    # Pre-existing PENDING execution with retry_count > 0 forwards retry_count to ARQ _job_id suffix
    ctx_retry = _seed_governance_context(db_session)
    exec_id_r = f"REM-EXEC-{ctx_retry['inc'].id.replace('INC-', '')}"
    db_session.add(
        RemediationExecutionRecord(
            id=exec_id_r,
            organization_id=ctx_retry["org"].id,
            incident_id=ctx_retry["inc"].id,
            remediation_plan_id=ctx_retry["gov"].remediation_plan_id,
            governance_request_id=ctx_retry["gov"].id,
            status="PENDING",
            current_step=0,
            total_steps=3,
            retry_count=2,
        )
    )
    db_session.commit()

    rr = client.post(
        f"/api/v1/governance/requests/{ctx_retry['gov'].id}/decision",
        headers={"Authorization": f"Bearer {ctx_retry['token']}"},
        json={"decision": "APPROVE", "justification": "Forward nonzero retry_count"},
    )
    assert rr.status_code == 200
    assert captured_job_ids[-1] == (
        "process_remediation_execution_closed_loop",
        exec_id_r,
        str(ctx_retry["org"].id),
        f"rem-job-{exec_id_r}-retry-2",
    )


def test_postgres_concurrent_governance_decisions_single_winner(monkeypatch):
    """Real PostgreSQL SELECT FOR UPDATE concurrency test racing APPROVE/APPROVE and APPROVE/REJECT."""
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

    monkeypatch.setattr(settings, "ENABLE_ASYNC_WORKERS", True)
    events = _spy_sse(monkeypatch)
    enqueued = []
    enqueue_lock = threading.Lock()

    async def _ok_ready(self):
        return None

    async def _capture_enqueue(self, execution_id, organization_id, retry_count=0):
        with enqueue_lock:
            enqueued.append((execution_id, organization_id, retry_count))
        return f"rem-exec:{execution_id}:{retry_count}"

    monkeypatch.setattr(TaskQueueService, "verify_queue_ready", _ok_ready)
    monkeypatch.setattr(TaskQueueService, "enqueue_remediation_execution_job", _capture_enqueue)

    pg_engine = create_engine(pg_url, pool_size=5, max_overflow=5)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    def _run_pg_race(decisions: tuple[str, str]):
        events.clear()
        enqueued.clear()
        setup_db = PgSession()
        org_id = user_id = role_id = proj_id = env_id = svc_id = inc_id = gov_id = None
        try:
            try:
                ctx = _seed_governance_context(setup_db)
                org_id = ctx["org"].id
                user_id = ctx["user"].id
                role_id = ctx["role"].id
                proj_id = ctx["proj"].id
                env_id = ctx["env"].id
                svc_id = ctx["svc"].id
                inc_id = ctx["inc"].id
                gov_id = ctx["gov"].id
            finally:
                setup_db.close()

            barrier = threading.Barrier(2)
            responses = []
            errors = []
            lock = threading.Lock()

            def _worker(decision: str):
                sess = PgSession()
                try:
                    u = sess.query(User).filter(User.id == user_id).first()
                    barrier.wait(timeout=10)
                    resp = asyncio.run(
                        governance_api.submit_governance_decision(
                            request_id=gov_id,
                            req=GovernanceDecisionRequest(decision=decision, justification=f"PG race {decision}"),
                            current_user=u,
                            db=sess,
                        )
                    )
                    with lock:
                        responses.append(resp)
                except Exception as exc:
                    with lock:
                        errors.append(exc)
                finally:
                    sess.close()

            t1 = threading.Thread(target=_worker, args=(decisions[0],))
            t2 = threading.Thread(target=_worker, args=(decisions[1],))
            t1.start()
            t2.start()
            t1.join(timeout=30)
            t2.join(timeout=30)

            assert not t1.is_alive() and not t2.is_alive()
            assert errors == []
            assert len(responses) == 2
            assert responses[0].status == responses[1].status

            verify_db = PgSession()
            try:
                final_gov = (
                    verify_db.query(GovernanceApprovalRequest)
                    .filter(GovernanceApprovalRequest.id == gov_id)
                    .first()
                )
                final_inc = (
                    verify_db.query(IncidentRecord)
                    .filter(IncidentRecord.id == inc_id)
                    .first()
                )
                executions = (
                    verify_db.query(RemediationExecutionRecord)
                    .filter(RemediationExecutionRecord.organization_id == org_id)
                    .all()
                )
                audits = (
                    verify_db.query(GovernanceAuditLog)
                    .filter(GovernanceAuditLog.organization_id == org_id)
                    .all()
                )
                assert len(audits) == 1
                assert len(events) == 3
                assert AuditChainService.verify_organization_chain(verify_db, org_id).status == "VALID"
                if final_gov.status == "APPROVED":
                    assert len(enqueued) == 1
                    assert len(executions) == 1
                    assert final_inc.status == "EXECUTING_REMEDIATION"
                    assert audits[0].event_type == "DECISION_APPROVED"
                else:
                    assert enqueued == []
                    assert executions == []
                    assert final_inc.status == "ESCALATED_MANUAL_INTERVENTION"
                    assert audits[0].event_type == "DECISION_REJECTED"
            finally:
                verify_db.close()
        finally:
            cleanup_db = PgSession()
            try:
                if org_id:
                    cleanup_db.query(RemediationExecutionRecord).filter(
                        RemediationExecutionRecord.organization_id == org_id
                    ).delete()
                    cleanup_db.query(GovernanceAuditLog).filter(
                        GovernanceAuditLog.organization_id == org_id
                    ).delete()
                if gov_id:
                    cleanup_db.query(GovernanceApprovalRequest).filter(
                        GovernanceApprovalRequest.id == gov_id
                    ).delete()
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
                if org_id:
                    cleanup_db.query(Organization).filter(Organization.id == org_id).delete()
                cleanup_db.commit()
            finally:
                cleanup_db.close()

    try:
        _run_pg_race(("APPROVE", "APPROVE"))
        _run_pg_race(("APPROVE", "REJECT"))
    finally:
        pg_engine.dispose()
