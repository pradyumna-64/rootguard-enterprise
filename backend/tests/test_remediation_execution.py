"""Integration tests for Sprint F5.12 Simulated Closed-Loop Remediation Execution & Post-Remediation Health Verification."""

import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.incident import IncidentRecord
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.remediation import RemediationExecutionRecord
from app.models.telemetry import TelemetrySource
from app.services.incident_generator import IncidentGeneratorService
from app.services.post_remediation_verifier import PostRemediationVerifierService
from app.services.remediation_executor import DEFAULT_SIMULATED_STEPS, RemediationExecutorService


def get_auth_token_and_org(client: TestClient, db_session: Session) -> tuple[str, str, User]:
    """Helper to register & authenticate user and return (token, org_id_str, user_model)."""
    email = f"rem_exec_{uuid.uuid4().hex[:6]}@enterprise.io"
    client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "SecurePassword123!",
            "full_name": "Remediation Exec Tester",
        },
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "SecurePassword123!"},
    )
    token = login_resp.json()["access_token"]

    user = db_session.query(User).filter(User.email == email).first()
    org = Organization(name=f"Org-{uuid.uuid4().hex[:4]}", slug=f"org-{uuid.uuid4().hex[:4]}")
    db_session.add(org)
    db_session.commit()
    db_session.refresh(org)

    role = Role(name="Owner", code="owner", organization_id=org.id)
    db_session.add(role)
    db_session.commit()
    db_session.refresh(role)

    mem = OrganizationMember(user_id=user.id, organization_id=org.id, role_id=role.id)
    db_session.add(mem)
    db_session.commit()

    return token, str(org.id), user


def setup_telemetry_source_and_service(db_session: Session, org_id: str) -> tuple[str, str]:
    """Seed a valid TelemetrySource, Project, Environment, BusinessFlow and Service for the org."""
    org_uuid = uuid.UUID(org_id)

    prj = Project(name="Test Project", organization_id=org_uuid)
    db_session.add(prj)
    db_session.commit()
    db_session.refresh(prj)

    env = Environment(name="Production", project_id=prj.id)
    db_session.add(env)
    db_session.commit()
    db_session.refresh(env)

    flow = BusinessFlow(name="Checkout Flow", environment_id=env.id, is_active=True)
    db_session.add(flow)
    db_session.commit()
    db_session.refresh(flow)

    svc = Service(name="payment-gateway", environment_id=env.id)
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)

    source = TelemetrySource(organization_id=org_uuid, name="Test Ingest Source", source_type="PROMETHEUS", is_active=True)
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    return str(source.id), str(svc.id)


def test_e2e_positive_closed_loop_remediation_execution(
    client: TestClient, db_session: Session, monkeypatch
):
    """Test 1 (Positive Path): Telemetry SLA breach -> Incident -> Governance APPROVE -> Simulated Remediation -> Health >= 80 -> RESOLVED."""
    import asyncio
    from datetime import datetime, timedelta, timezone
    import app.api.v1.governance as governance_module
    import app.workers.remediation_worker as remediation_worker
    from app.models.telemetry import TelemetryEvent

    token, org_id, user = get_auth_token_and_org(client, db_session)
    source_id, svc_id = setup_telemetry_source_and_service(db_session, org_id)
    IncidentGeneratorService.clear_cache()

    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "source_id": source_id,
        "service_id": svc_id,
        "event_type": "METRIC",
        "metric_name": "http_request_duration",
        "latency_ms": 1600.0,
        "status_code": 500,
        "error_count": 20,
    }

    # 1. Telemetry Ingest -> Closed Loop creates Incident & Governance Request
    ingest_res = client.post("/api/v1/telemetry/ingest", headers=headers, json=payload)
    assert ingest_res.status_code == 202

    inc = db_session.query(IncidentRecord).filter(IncidentRecord.service_name == "payment-gateway").first()
    assert inc is not None
    assert inc.status == "OPEN"

    gov_req = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.incident_id == inc.id).first()
    assert gov_req is not None
    assert gov_req.status == "PENDING"

    # 2. Human APPROVE Decision (capture dispatch so fresh healthy telemetry can precede verification)
    real_worker = remediation_worker.process_remediation_execution_closed_loop
    dispatched_calls = []

    def _capture_dispatch(ctx, execution_id_str, org_id_str, **kwargs):
        dispatched_calls.append((execution_id_str, org_id_str))

        async def _noop() -> bool:
            return True

        return _noop()

    monkeypatch.setattr(
        governance_module,
        "process_remediation_execution_closed_loop",
        _capture_dispatch,
    )

    decision_res = client.post(
        f"/api/v1/governance/requests/{gov_req.id}/decision",
        headers=headers,
        json={
            "decision": "APPROVE",
            "reviewer": "senior_sre@enterprise.io",
            "justification": "Approved simulated remediation execution.",
        },
    )
    assert decision_res.status_code == 200
    assert decision_res.json()["status"] == "APPROVED"
    assert len(dispatched_calls) == 1

    # 3. Execute real worker -> advances to VERIFYING with durable deadline (no premature rollback)
    dispatched_exec_id, dispatched_org_id = dispatched_calls[0]
    worker_pending = asyncio.run(
        real_worker({}, dispatched_exec_id, dispatched_org_id, db=db_session)
    )
    assert worker_pending is False

    exec_rec = db_session.query(RemediationExecutionRecord).filter(
        RemediationExecutionRecord.governance_request_id == gov_req.id
    ).first()
    assert exec_rec is not None
    assert exec_rec.status == "VERIFYING"
    assert exec_rec.health_verification_status == "PENDING"
    assert exec_rec.verification_started_at is not None
    assert exec_rec.verification_deadline_at is not None

    # Persist sufficient genuine healthy telemetry strictly within [verification_started_at, verification_deadline_at]
    for idx in range(3):
        healthy_ts = exec_rec.verification_started_at + timedelta(seconds=10 + idx)
        healthy_event = TelemetryEvent(
            organization_id=uuid.UUID(org_id),
            source_id=uuid.UUID(source_id),
            service_id=uuid.UUID(svc_id),
            event_type="METRIC",
            metric_name="http_request_duration",
            latency_ms=40.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": "payment-gateway"},
            timestamp=healthy_ts,
            created_at=healthy_ts,
        )
        db_session.add(healthy_event)
    db_session.commit()

    decision = asyncio.run(
        RemediationExecutorService().evaluate_and_finalize_verification(
            db=db_session,
            execution_id=dispatched_exec_id,
            organization_id=uuid.UUID(dispatched_org_id),
            evaluated_at=exec_rec.verification_started_at + timedelta(seconds=15),
        )
    )
    assert decision.outcome.value == "VERIFIED_PASS"

    # 4. Verify RemediationExecutionRecord completed with SUCCESS
    exec_rec = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.governance_request_id == gov_req.id).first()
    assert exec_rec is not None
    assert exec_rec.status == "SUCCESS"
    assert exec_rec.current_step == exec_rec.total_steps
    assert exec_rec.health_verification_status == "PASSED"
    assert exec_rec.health_score_post >= 80.0
    assert "[SIMULATED EXECUTION STARTED]" in exec_rec.execution_logs
    assert "[HEALTH VERIFICATION PASSED]" in exec_rec.execution_logs

    # 4. Verify Incident state transitioned to RESOLVED
    db_session.refresh(inc)
    assert inc.status == "RESOLVED"

    # 5. Verify Audit Logs recorded HMAC signatures
    audit_logs = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == inc.id).all()
    assert len(audit_logs) >= 2
    event_types = [a.event_type for a in audit_logs]
    assert "DECISION_APPROVED" in event_types
    assert "REMEDIATION_HEALTH_VERIFICATION_PASSED" in event_types
    for a in audit_logs:
        assert len(a.hmac_signature) == 64


def test_human_governance_reject_path(client: TestClient, db_session: Session):
    """Test 2 (Negative Path - REJECT): Human REJECT -> ESCALATED_MANUAL_INTERVENTION, zero remediation execution."""
    token, org_id, user = get_auth_token_and_org(client, db_session)
    source_id, svc_id = setup_telemetry_source_and_service(db_session, org_id)
    IncidentGeneratorService.clear_cache()

    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "source_id": source_id,
        "service_id": svc_id,
        "event_type": "METRIC",
        "metric_name": "http_request_duration",
        "latency_ms": 1700.0,
        "status_code": 503,
        "error_count": 35,
    }

    client.post("/api/v1/telemetry/ingest", headers=headers, json=payload)
    inc = db_session.query(IncidentRecord).filter(IncidentRecord.service_name == "payment-gateway").first()
    assert inc is not None

    gov_req = db_session.query(GovernanceApprovalRequest).filter(GovernanceApprovalRequest.incident_id == inc.id).first()
    assert gov_req is not None

    # Human REJECT Decision
    decision_res = client.post(
        f"/api/v1/governance/requests/{gov_req.id}/decision",
        headers=headers,
        json={
            "decision": "REJECT",
            "reviewer": "compliance_lead@enterprise.io",
            "justification": "Risk too high during trading freeze window.",
        },
    )
    assert decision_res.status_code == 200
    assert decision_res.json()["status"] == "REJECTED"

    # Verify incident transitioned to ESCALATED_MANUAL_INTERVENTION
    db_session.refresh(inc)
    assert inc.status == "ESCALATED_MANUAL_INTERVENTION"

    # Verify zero RemediationExecutionRecord created
    exec_rec = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.governance_request_id == gov_req.id).first()
    assert exec_rec is None

    # Audit log check
    audit_logs = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == inc.id).all()
    assert any(a.event_type == "DECISION_REJECTED" for a in audit_logs)


def test_post_remediation_health_verification_failure_and_rollback(client: TestClient, db_session: Session):
    """Test 3 (Negative Path - Health Verification Failure): Health < 80.0 -> Simulated Rollback -> FAILED_ROLLBACK & ESCALATED_MANUAL_INTERVENTION."""
    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org_uuid,
        title="Database Connection Exhaustion",
        service_name="payment-gateway",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc)
    db_session.commit()

    approved_steps = [
        {
            "step_number": 1,
            "name": "Adjust Connection Pool Allocation",
            "action": "SCALE_POOL_SIZE",
            "target": "payment-gateway-db-pool",
            "simulated_command": "simulated_scale_db_pool --max-connections=50",
        },
        {
            "step_number": 2,
            "name": "Drain and Terminate Idle DB Connections",
            "action": "TERMINATE_IDLE_CONNECTIONS",
            "target": "payment-gateway-db",
            "simulated_command": "simulated_kill_idle_connections --idle-timeout=15s",
        },
    ]

    gov_req = GovernanceApprovalRequest(
        id="REQ-APP-TEST",
        organization_id=org_uuid,
        incident_id=inc.id,
        remediation_plan_id="rem-plan-test",
        action_title="Adjust Connection Pool Allocation",
        status="APPROVED",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org_uuid,
        incident_id=inc.id,
        remediation_plan_id="rem-plan-test",
        governance_request_id="REQ-APP-TEST",
        status="PENDING",
        total_steps=len(approved_steps),
        step_details=approved_steps,
    )
    db_session.add(exec_rec)
    db_session.commit()

    executor = RemediationExecutorService()
    import asyncio
    from datetime import timedelta
    from app.models.telemetry import TelemetryEvent, TelemetrySource

    src = TelemetrySource(
        organization_id=org_uuid,
        name="rem-neg-source",
        source_type="OTLP",
        is_active=True,
    )
    db_session.add(src)
    db_session.flush()

    initial_success = asyncio.run(
        executor.execute_remediation(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org_uuid,
        )
    )
    assert initial_success is False
    db_session.refresh(exec_rec)
    assert exec_rec.status == "VERIFYING"

    # Seed degraded telemetry (error_rate=25.0%, latency=250ms -> health score 45.0 < 80.0)
    for idx in range(3):
        ts = exec_rec.verification_started_at + timedelta(seconds=idx + 1)
        db_session.add(
            TelemetryEvent(
                organization_id=org_uuid,
                source_id=src.id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=250.0,
                status_code=503,
                error_count=5,
                request_count=20,
                payload_json={"service_name": "payment-gateway"},
                timestamp=ts,
                created_at=ts,
            )
        )
    db_session.commit()

    decision = asyncio.run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org_uuid,
            evaluated_at=exec_rec.verification_started_at + timedelta(seconds=5),
        )
    )

    assert decision.outcome.value == "VERIFIED_FAIL"

    db_session.refresh(exec_rec)
    db_session.refresh(inc)

    assert exec_rec.status == "FAILED_ROLLBACK"
    assert exec_rec.health_verification_status == "FAILED"
    assert exec_rec.health_score_post == 45.0
    assert "[SIMULATED ROLLBACK EXECUTED]" in exec_rec.execution_logs

    assert inc.status == "ESCALATED_MANUAL_INTERVENTION"

    audit_logs = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == inc.id).all()
    assert any(a.event_type == "REMEDIATION_HEALTH_VERIFICATION_FAILED" for a in audit_logs)


def test_remediation_execution_api_endpoints_and_tenant_isolation(client: TestClient, db_session: Session):
    """Test 4: API routes (GET list, GET by ID, POST retry) and strict multi-tenant isolation."""
    token_a, org_a, user_a = get_auth_token_and_org(client, db_session)
    token_b, org_b, user_b = get_auth_token_and_org(client, db_session)

    org_a_uuid = uuid.UUID(org_a)
    org_b_uuid = uuid.UUID(org_b)

    gov_req_a = GovernanceApprovalRequest(
        id="REQ-A",
        organization_id=org_a_uuid,
        incident_id="INC-A",
        remediation_plan_id="REM-A",
        action_title="Remediation Plan A",
        status="APPROVED",
    )
    db_session.add(gov_req_a)

    rec_a = RemediationExecutionRecord(
        id=f"REM-EXEC-A-{uuid.uuid4().hex[:4]}",
        organization_id=org_a_uuid,
        incident_id="INC-A",
        remediation_plan_id="REM-A",
        governance_request_id="REQ-A",
        status="FAILED_ROLLBACK",
    )
    db_session.add(rec_a)

    rec_b = RemediationExecutionRecord(
        id=f"REM-EXEC-B-{uuid.uuid4().hex[:4]}",
        organization_id=org_b_uuid,
        incident_id="INC-B",
        remediation_plan_id="REM-B",
        governance_request_id="REQ-B",
        status="SUCCESS",
    )
    db_session.add(rec_b)
    db_session.commit()

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 1. User A lists executions -> sees rec_a, DOES NOT see rec_b
    list_res_a = client.get("/api/v1/remediation/executions", headers=headers_a)
    assert list_res_a.status_code == 200
    ids_a = [r["id"] for r in list_res_a.json()]
    assert rec_a.id in ids_a
    assert rec_b.id not in ids_a

    # 2. User A gets rec_a detail -> 200
    get_res_a = client.get(f"/api/v1/remediation/executions/{rec_a.id}", headers=headers_a)
    assert get_res_a.status_code == 200
    assert get_res_a.json()["id"] == rec_a.id

    # 3. User A attempts to get User B's execution -> 404 NOT FOUND (tenant isolated)
    get_res_b_from_a = client.get(f"/api/v1/remediation/executions/{rec_b.id}", headers=headers_a)
    assert get_res_b_from_a.status_code == 404

    # 4. User A retries rec_a (status FAILED_ROLLBACK) -> 200 OK, status transitions to PENDING
    retry_res = client.post(
        f"/api/v1/remediation/executions/{rec_a.id}/retry",
        headers=headers_a,
        json={"reason": "Operator manually re-triggered retry"},
    )
    assert retry_res.status_code == 200

    # 5. User A attempts to retry User B's execution -> 404 NOT FOUND
    retry_cross_tenant = client.post(
        f"/api/v1/remediation/executions/{rec_b.id}/retry",
        headers=headers_a,
        json={"reason": "Malicious cross tenant retry"},
    )
    assert retry_cross_tenant.status_code == 404


def test_governance_decision_double_submit_concurrency_protection(client: TestClient, db_session: Session):
    """Test 5: Governance decision double submit returns deterministic response without duplicate executions."""
    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-DS-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=f"INC-DS-{uuid.uuid4().hex[:6]}",
        remediation_plan_id="REM-DS",
        action_title="Recycle DB Connection Pool",
        status="PENDING",
    )
    db_session.add(gov_req)
    db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "decision": "APPROVE",
        "reviewer": "operator@enterprise.io",
        "justification": "First submit approval.",
    }

    # First Submit -> 200 APPROVED
    res1 = client.post(f"/api/v1/governance/requests/{gov_req.id}/decision", headers=headers, json=payload)
    assert res1.status_code == 200
    assert res1.json()["status"] == "APPROVED"

    exec_count1 = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.governance_request_id == gov_req.id).count()
    assert exec_count1 == 1

    # Second Submit (Double Submit) -> Returns 200 APPROVED deterministically without duplicating executions
    payload2 = {
        "decision": "APPROVE",
        "reviewer": "operator2@enterprise.io",
        "justification": "Second submit approval attempt.",
    }
    res2 = client.post(f"/api/v1/governance/requests/{gov_req.id}/decision", headers=headers, json=payload2)
    assert res2.status_code == 200
    assert res2.json()["status"] == "APPROVED"

    exec_count2 = db_session.query(RemediationExecutionRecord).filter(RemediationExecutionRecord.governance_request_id == gov_req.id).count()
    assert exec_count2 == 1  # No duplicate execution created


def test_worker_stage_checkpointing_and_recovery(client: TestClient, db_session: Session):
    """Test 6: Worker resumes execution from last completed step checkpoint after interruption."""
    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    inc = IncidentRecord(
        id="INC-CHK",
        organization_id=org_uuid,
        title="Interrupted Incident",
        service_name="payment-gateway",
        severity="HIGH",
        status="EXECUTING_REMEDIATION",
    )
    db_session.add(inc)

    gov_req = GovernanceApprovalRequest(
        id="REQ-CHK",
        organization_id=org_uuid,
        incident_id="INC-CHK",
        remediation_plan_id="REM-CHK",
        action_title="Scale Pool and Flush Cache",
        status="APPROVED",
    )
    db_session.add(gov_req)

    rec = RemediationExecutionRecord(
        id=f"REM-CHK-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id="INC-CHK",
        remediation_plan_id="REM-CHK",
        governance_request_id="REQ-CHK",
        status="EXECUTING",
        current_step=1,  # Simulated crash after step 1 completed (starting at step 2)
        total_steps=3,
        step_details=[
            {"step_number": 1, "name": "Scale Pool", "status": "COMPLETED"},
            {"step_number": 2, "name": "Flush Cache", "status": "PENDING"},
            {"step_number": 3, "name": "Restart Workers", "status": "PENDING"},
        ],
        execution_logs="Step 1 completed before crash.\n",
    )
    db_session.add(rec)
    db_session.commit()

    executor = RemediationExecutorService()
    import asyncio
    from datetime import timedelta
    from app.models.telemetry import TelemetryEvent, TelemetrySource

    src = TelemetrySource(
        organization_id=org_uuid,
        name="rem-chk-source",
        source_type="OTLP",
        is_active=True,
    )
    db_session.add(src)
    db_session.flush()

    initial_ok = asyncio.run(
        executor.execute_remediation(
            db=db_session,
            execution_id=rec.id,
            organization_id=org_uuid,
        )
    )
    assert initial_ok is False
    db_session.refresh(rec)
    assert rec.status == "VERIFYING"
    assert rec.current_step == 3

    for idx in range(3):
        ts = rec.verification_started_at + timedelta(seconds=idx + 1)
        db_session.add(
            TelemetryEvent(
                organization_id=org_uuid,
                source_id=src.id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=30.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": "payment-gateway"},
                timestamp=ts,
                created_at=ts,
            )
        )
    db_session.commit()

    decision = asyncio.run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=rec.id,
            organization_id=org_uuid,
            evaluated_at=rec.verification_started_at + timedelta(seconds=5),
        )
    )

    assert decision.outcome.value == "VERIFIED_PASS"
    db_session.refresh(rec)
    assert rec.status == "SUCCESS"
    assert rec.current_step == 3
    assert rec.health_verification_status == "PASSED"


def test_worker_blocks_execution_when_governance_request_pending(client: TestClient, db_session: Session):
    """RG-GOV-001 Test: Remediation worker blocks execution if governance request status is PENDING."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-PENDING-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=f"INC-{uuid.uuid4().hex[:6]}",
        remediation_plan_id="REM-PENDING",
        action_title="Restart Workers",
        status="PENDING",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-PEND-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=gov_req.incident_id,
        remediation_plan_id="REM-PENDING",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    success = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )

    assert success is False
    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert exec_rec.current_step == 0
    assert "status is 'PENDING', expected 'APPROVED'" in (exec_rec.last_error or "")

    # Verify audit log entry
    audit = db_session.query(GovernanceAuditLog).filter(
        GovernanceAuditLog.organization_id == org_uuid,
        GovernanceAuditLog.event_type == "REMEDIATION_EXECUTION_BLOCKED"
    ).first()
    assert audit is not None


def test_worker_blocks_execution_when_governance_request_rejected(client: TestClient, db_session: Session):
    """RG-GOV-001 Test: Remediation worker blocks execution if governance request status is REJECTED."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-REJ-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=f"INC-{uuid.uuid4().hex[:6]}",
        remediation_plan_id="REM-REJ",
        action_title="Restart Workers",
        status="REJECTED",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-REJ-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=gov_req.incident_id,
        remediation_plan_id="REM-REJ",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    success = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )

    assert success is False
    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert exec_rec.current_step == 0
    assert "status is 'REJECTED', expected 'APPROVED'" in (exec_rec.last_error or "")


def test_worker_blocks_execution_when_governance_request_missing(client: TestClient, db_session: Session):
    """RG-GOV-001 Test: Remediation worker blocks execution if governance request does not exist."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-MISSING-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id="INC-MISSING",
        remediation_plan_id="REM-MISSING",
        governance_request_id="NON_EXISTENT_REQ_ID",
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    success = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )

    assert success is False
    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert exec_rec.current_step == 0
    assert "not found" in (exec_rec.last_error or "")


def test_worker_blocks_execution_when_governance_request_cross_tenant(client: TestClient, db_session: Session):
    """RG-GOV-001 Test: Remediation worker blocks execution if governance request belongs to another tenant."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    token_a, org_a, user_a = get_auth_token_and_org(client, db_session)
    token_b, org_b, user_b = get_auth_token_and_org(client, db_session)

    org_a_uuid = uuid.UUID(org_a)
    org_b_uuid = uuid.UUID(org_b)

    # Org B owns the approved request
    gov_req_b = GovernanceApprovalRequest(
        id=f"REQ-B-{uuid.uuid4().hex[:6]}",
        organization_id=org_b_uuid,
        incident_id="INC-B",
        remediation_plan_id="REM-B",
        action_title="Restart Workers",
        status="APPROVED",
    )
    db_session.add(gov_req_b)

    # Org A maliciously or erroneously references Org B's request
    exec_rec_a = RemediationExecutionRecord(
        id=f"REM-EXEC-CROSS-{uuid.uuid4().hex[:6]}",
        organization_id=org_a_uuid,
        incident_id="INC-A",
        remediation_plan_id="REM-A",
        governance_request_id=gov_req_b.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec_a)
    db_session.commit()

    success = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec_a.id, org_a, db=db_session)
    )

    assert success is False
    db_session.refresh(exec_rec_a)
    assert exec_rec_a.status == "FAILED"
    assert exec_rec_a.current_step == 0
    assert "belongs to another organization" in (exec_rec_a.last_error or "")

    # Foreign tenant record in Org B is completely unchanged
    db_session.refresh(gov_req_b)
    assert gov_req_b.status == "APPROVED"
    assert gov_req_b.organization_id == org_b_uuid


def test_direct_executor_blocks_execution_without_approved_governance(client: TestClient, db_session: Session):
    """RG-GOV-001 Test: Direct RemediationExecutorService invocation blocks execution when governance request is missing/unapproved."""
    import asyncio

    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    # 1. Non-existent governance request
    exec_rec1 = RemediationExecutionRecord(
        id=f"REM-DIR-1-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id="INC-DIR-1",
        remediation_plan_id="REM-DIR-1",
        governance_request_id="NON-EXISTENT",
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec1)

    # 2. Unapproved (PENDING) governance request
    gov_req2 = GovernanceApprovalRequest(
        id=f"REQ-DIR-2-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id="INC-DIR-2",
        remediation_plan_id="REM-DIR-2",
        action_title="Restart Workers",
        status="PENDING",
    )
    db_session.add(gov_req2)
    exec_rec2 = RemediationExecutionRecord(
        id=f"REM-DIR-2-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=gov_req2.incident_id,
        remediation_plan_id="REM-DIR-2",
        governance_request_id=gov_req2.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec2)
    db_session.commit()

    executor = RemediationExecutorService()

    # Case 1: Missing
    res1 = asyncio.run(
        executor.execute_remediation(
            db=db_session,
            execution_id=exec_rec1.id,
            organization_id=org_uuid,
        )
    )
    assert res1 is False
    db_session.refresh(exec_rec1)
    assert exec_rec1.status == "FAILED"
    assert exec_rec1.current_step == 0
    assert "not found" in (exec_rec1.last_error or "")

    # Case 2: Unapproved (PENDING)
    res2 = asyncio.run(
        executor.execute_remediation(
            db=db_session,
            execution_id=exec_rec2.id,
            organization_id=org_uuid,
        )
    )
    assert res2 is False
    db_session.refresh(exec_rec2)
    assert exec_rec2.status == "FAILED"
    assert exec_rec2.current_step == 0
    assert "status is 'PENDING', expected 'APPROVED'" in (exec_rec2.last_error or "")


def test_worker_and_executor_idempotency_on_success(client: TestClient, db_session: Session):
    """RG-GOV-001 Test: Already finalized SUCCESS execution remains unchanged (idempotent)."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-IDEMP-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=f"INC-{uuid.uuid4().hex[:6]}",
        remediation_plan_id="REM-IDEMP",
        action_title="Restart Workers",
        status="APPROVED",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-IDEMP-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=gov_req.incident_id,
        remediation_plan_id="REM-IDEMP",
        governance_request_id=gov_req.id,
        status="SUCCESS",
        current_step=3,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
        execution_logs="Prior successful run.\n",
    )
    db_session.add(exec_rec)
    db_session.commit()

    # 1. Run through worker
    worker_res = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )
    assert worker_res is True
    db_session.refresh(exec_rec)
    assert exec_rec.status == "SUCCESS"
    assert exec_rec.current_step == 3

    # 2. Run directly through executor
    executor = RemediationExecutorService()
    exec_res = asyncio.run(
        executor.execute_remediation(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org_uuid,
        )
    )
    assert exec_res is True
    db_session.refresh(exec_rec)
    assert exec_rec.status == "SUCCESS"
    assert exec_rec.current_step == 3


def test_audit_failure_handling_does_not_set_failed_rollback(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    """Stage 2.1B Test: Audit logging failure sets FAILED (not FAILED_ROLLBACK) and surfaces error clearly."""
    import asyncio
    from app.services.audit_chain import AuditChainService
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    # 1. Test audit failure on blocked path (e.g. PENDING approval)
    gov_req = GovernanceApprovalRequest(
        id=f"REQ-AUDFAIL-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=f"INC-{uuid.uuid4().hex[:6]}",
        remediation_plan_id="REM-AUDFAIL",
        action_title="Restart Workers",
        status="PENDING",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-AUDFAIL-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=gov_req.incident_id,
        remediation_plan_id="REM-AUDFAIL",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    # Force AuditChainService.create_audit_entry to raise
    def mock_failing_audit(*args, **kwargs):
        raise RuntimeError("Simulated cryptographic audit failure: HMAC hardware token unavailable.")

    monkeypatch.setattr(AuditChainService, "create_audit_entry", mock_failing_audit)

    success = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )

    assert success is False
    db_session.refresh(exec_rec)
    # Crucial check: Must be FAILED, NOT FAILED_ROLLBACK (no rollback was performed)
    assert exec_rec.status == "FAILED"
    assert exec_rec.status != "FAILED_ROLLBACK"
    assert exec_rec.current_step == 0
    # Audit failure must be surfaced and observable
    assert "Simulated cryptographic audit failure" in (exec_rec.last_error or "")
    assert "Audit log failed" in (exec_rec.last_error or "")


def test_duplicate_execution_attempts_do_not_run_steps_twice(
    client: TestClient, db_session: Session
):
    """Stage 2.1B Test: Concurrency guard blocks duplicate worker dispatch and prevents duplicate step execution."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    token, org_id, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id)

    # 1. Seed Incident, Approved request & execution
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        title="Test Duplicate Concurrency Incident",
        service_name="payment-gateway",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc)

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-DUP-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=inc.id,
        remediation_plan_id="REM-DUP",
        action_title="Adjust Connection Pool Allocation",
        status="APPROVED",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-DUP-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=inc.id,
        remediation_plan_id="REM-DUP",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=[
            {"step_number": 1, "name": "Step 1", "simulated_command": "cmd1", "status": "PENDING"},
            {"step_number": 2, "name": "Step 2", "simulated_command": "cmd2", "status": "PENDING"},
            {"step_number": 3, "name": "Step 3", "simulated_command": "cmd3", "status": "PENDING"},
        ],
    )
    db_session.add(exec_rec)
    db_session.commit()

    # First execution advances steps cleanly to VERIFYING, then persisted healthy telemetry finalizes SUCCESS
    from datetime import timedelta
    from app.models.telemetry import TelemetryEvent, TelemetrySource

    src = TelemetrySource(
        organization_id=org_uuid,
        name="rem-dup-source",
        source_type="OTLP",
        is_active=True,
    )
    db_session.add(src)
    db_session.flush()

    res1 = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )
    assert res1 is False
    db_session.refresh(exec_rec)
    assert exec_rec.status == "VERIFYING"
    assert exec_rec.current_step == 3

    for idx in range(3):
        ts = exec_rec.verification_started_at + timedelta(seconds=idx + 1)
        db_session.add(
            TelemetryEvent(
                organization_id=org_uuid,
                source_id=src.id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=30.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": "payment-gateway"},
                timestamp=ts,
                created_at=ts,
            )
        )
    db_session.commit()

    decision = asyncio.run(
        RemediationExecutorService().evaluate_and_finalize_verification(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org_uuid,
            evaluated_at=exec_rec.verification_started_at + timedelta(seconds=5),
        )
    )
    assert decision.outcome.value == "VERIFIED_PASS"
    db_session.refresh(exec_rec)
    assert exec_rec.status == "SUCCESS"
    assert exec_rec.current_step == 3

    # Duplicate execution dispatch on finalized SUCCESS record returns True idempotently without re-executing steps
    res2 = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )
    assert res2 is True
    db_session.refresh(exec_rec)
    assert exec_rec.status == "SUCCESS"
    assert exec_rec.current_step == 3

    # 2. Test duplicate dispatch while execution is already in EXECUTING state
    exec_rec_active = RemediationExecutionRecord(
        id=f"REM-EXEC-ACTIVE-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id=gov_req.incident_id,
        remediation_plan_id="REM-DUP",
        governance_request_id=gov_req.id,
        status="EXECUTING",
        current_step=1,
        total_steps=3,
        step_details=[
            {"step_number": 1, "name": "Step 1", "simulated_command": "cmd1", "status": "COMPLETED"},
            {"step_number": 2, "name": "Step 2", "simulated_command": "cmd2", "status": "PENDING"},
            {"step_number": 3, "name": "Step 3", "simulated_command": "cmd3", "status": "PENDING"},
        ],
    )
    db_session.add(exec_rec_active)
    db_session.commit()

    # Second worker attempts to dispatch duplicate active execution -> rejected by concurrency guard
    dup_res = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec_active.id, org_id, db=db_session)
    )
    assert dup_res is False
    db_session.refresh(exec_rec_active)
    # State and step count are untouched: steps were NOT executed twice
    assert exec_rec_active.status == "EXECUTING"
    assert exec_rec_active.current_step == 1


def test_remediation_worker_blocks_approved_dual_person(db_session: Session):
    """RG-SEC-001 / RG-GOV-001: Worker blocks an already APPROVED DUAL_PERSON request and produces audit evidence."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    org = Organization(name="Dual Worker Org", slug=f"dualworker-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()
    org_id = str(org.id)

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-DUAL-WORKER-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-DUAL",
        action_title="Dual Sign-Off Action",
        sign_off_level="DUAL_PERSON",
        status="APPROVED",
        reviewer="Legacy Single Approver",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-DUAL-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        remediation_plan_id="REM-DUAL",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    # Worker attempts execution -> blocked!
    res = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )
    assert res is False

    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert "DUAL_PERSON" in exec_rec.last_error
    assert exec_rec.current_step == 0

    # Verify audit evidence for blocked execution
    audit = (
        db_session.query(GovernanceAuditLog)
        .filter(
            GovernanceAuditLog.organization_id == org.id,
            GovernanceAuditLog.event_type == "REMEDIATION_EXECUTION_BLOCKED",
        )
        .first()
    )
    assert audit is not None
    assert "DUAL_PERSON" in audit.description


def test_remediation_executor_blocks_approved_dual_person(db_session: Session):
    """RG-SEC-001 / RG-GOV-001: Executor independently blocks an already APPROVED DUAL_PERSON request."""
    import asyncio

    org = Organization(name="Dual Exec Org", slug=f"dualexec-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-DUAL-EXEC-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-DUAL-EX",
        action_title="Dual Action Direct Exec",
        sign_off_level="DUAL_PERSON",
        status="APPROVED",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-DUAL-EX-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        remediation_plan_id="REM-DUAL-EX",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    executor = RemediationExecutorService()
    res = asyncio.run(
        executor.execute_remediation(db=db_session, execution_id=exec_rec.id, organization_id=org.id)
    )
    assert res is False

    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert "DUAL_PERSON" in exec_rec.last_error
    assert exec_rec.current_step == 0


def test_remediation_retry_blocks_dual_person(client: TestClient, db_session: Session):
    """RG-SEC-001 / RG-GOV-001: Retry endpoint rejects retry for DUAL_PERSON executions with HTTP 403."""
    token, org_id_str, user = get_auth_token_and_org(client, db_session)
    org_uuid = uuid.UUID(org_id_str)

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-DUAL-RETRY-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-DUAL-RETRY",
        action_title="Dual Sign-Off Retry Test",
        sign_off_level="DUAL_PERSON",
        status="APPROVED",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-DUAL-RETRY-{uuid.uuid4().hex[:6]}",
        organization_id=org_uuid,
        incident_id="INC-9041",
        remediation_plan_id="REM-DUAL-RETRY",
        governance_request_id=gov_req.id,
        status="FAILED",
        last_error="Execution blocked: DUAL_PERSON sign-off level requires unsupported two-person workflow.",
        retry_count=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    headers = {"Authorization": f"Bearer {token}"}
    resp = client.post(f"/api/v1/remediation/executions/{exec_rec.id}/retry", headers=headers, json={})
    assert resp.status_code == 403
    assert "dual_person" in resp.json()["detail"].lower()

    db_session.refresh(exec_rec)
    # Status remains FAILED; retry_count was NOT incremented
    assert exec_rec.status == "FAILED"
    assert exec_rec.retry_count == 0


def test_remediation_worker_and_executor_accept_policy_engine_approved(db_session: Session):
    """Test Component A: Worker and executor accept and successfully execute policy-engine-approved requests."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    org = Organization(name="Auto Exec Org", slug=f"autoexec-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()
    org_id = str(org.id)

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-AUTO-POLICY-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        service_name="payment-gateway",
        remediation_plan_id="REM-AUTO-POLICY",
        action_title="Automated Pool Recycle",
        sign_off_level="AUTOMATED",
        status="APPROVED",
        reviewer="ROOTGUARD_POLICY_ENGINE (AUTOMATED)",
        justification="Pre-approved policy evaluation.",
    )
    inc = IncidentRecord(
        id="INC-9041",
        organization_id=org.id,
        title="Payment Gateway Latency Surge",
        service_name="payment-gateway",
        severity="HIGH",
        status="EXECUTING_REMEDIATION",
    )
    db_session.add_all([gov_req, inc])
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-AUTO-POLICY-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-9041",
        remediation_plan_id="REM-AUTO-POLICY",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    from datetime import timedelta
    from app.models.telemetry import TelemetryEvent, TelemetrySource

    src = TelemetrySource(
        organization_id=org.id,
        name="rem-auto-source",
        source_type="OTLP",
        is_active=True,
    )
    db_session.add(src)
    db_session.flush()

    # Worker executes policy-engine-approved request into VERIFYING, then verified healthy telemetry resolves it
    res = asyncio.run(
        process_remediation_execution_closed_loop({}, exec_rec.id, org_id, db=db_session)
    )
    assert res is False
    db_session.refresh(exec_rec)
    assert exec_rec.status == "VERIFYING"
    assert exec_rec.current_step == 3

    for idx in range(3):
        ts = exec_rec.verification_started_at + timedelta(seconds=idx + 1)
        db_session.add(
            TelemetryEvent(
                organization_id=org.id,
                source_id=src.id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=40.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": "payment-gateway"},
                timestamp=ts,
                created_at=ts,
            )
        )
    db_session.commit()

    decision = asyncio.run(
        RemediationExecutorService().evaluate_and_finalize_verification(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org.id,
            evaluated_at=exec_rec.verification_started_at + timedelta(seconds=5),
        )
    )
    assert decision.outcome.value == "VERIFIED_PASS"

    db_session.refresh(exec_rec)
    assert exec_rec.status == "SUCCESS"
    assert exec_rec.current_step == 3
    assert exec_rec.health_score_post >= 80.0


# ============================================================================
# RG-OBS-001: Remediation Executor Incident Precondition Validation Tests
# ============================================================================

def test_remediation_executor_blocks_when_incident_missing_in_org(db_session: Session):
    """RG-OBS-001 Test 1: Executor blocks execution immediately when referenced incident does not exist."""
    import asyncio

    org = Organization(name="Missing Inc Org", slug=f"missinginc-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-MISSING-INC-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-DOES-NOT-EXIST",
        service_name="payment-gateway",
        remediation_plan_id="REM-MISSING-INC",
        action_title="Restart Workers",
        status="APPROVED",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-MISSING-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-DOES-NOT-EXIST",
        remediation_plan_id="REM-MISSING-INC",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    executor = RemediationExecutorService()
    success = asyncio.run(
        executor.execute_remediation(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org.id,
        )
    )
    assert success is False

    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert exec_rec.current_step == 0  # Zero steps executed
    assert "not found in organization" in (exec_rec.last_error or "")

    # Verify safe blocked audit entry exists
    audit = (
        db_session.query(GovernanceAuditLog)
        .filter(
            GovernanceAuditLog.organization_id == org.id,
            GovernanceAuditLog.event_type == "REMEDIATION_EXECUTION_BLOCKED",
        )
        .first()
    )
    assert audit is not None


def test_remediation_executor_blocks_when_incident_belongs_to_foreign_organization(db_session: Session):
    """RG-OBS-001 Test 2: Executor blocks execution when referenced incident belongs to another organization."""
    import asyncio

    org_a = Organization(name="Exec Org A", slug=f"exec-a-{uuid.uuid4().hex[:6]}")
    org_b = Organization(name="Exec Org B", slug=f"exec-b-{uuid.uuid4().hex[:6]}")
    db_session.add_all([org_a, org_b])
    db_session.commit()

    # Incident belongs to Org B
    inc_b = IncidentRecord(
        id=f"INC-ORG-B-{uuid.uuid4().hex[:6]}",
        organization_id=org_b.id,
        title="Foreign Incident",
        service_name="payment-gateway",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc_b)
    db_session.commit()

    # Governance in Org A points to inc_b
    gov_req_a = GovernanceApprovalRequest(
        id=f"REQ-CROSS-INC-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        incident_id=inc_b.id,
        service_name="payment-gateway",
        remediation_plan_id="REM-CROSS-INC",
        action_title="Restart Workers",
        status="APPROVED",
    )
    db_session.add(gov_req_a)
    db_session.commit()

    # Execution in Org A points to inc_b
    exec_rec_a = RemediationExecutionRecord(
        id=f"REM-EXEC-CROSS-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        incident_id=inc_b.id,
        remediation_plan_id="REM-CROSS-INC",
        governance_request_id=gov_req_a.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec_a)
    db_session.commit()

    executor = RemediationExecutorService()
    success = asyncio.run(
        executor.execute_remediation(
            db=db_session,
            execution_id=exec_rec_a.id,
            organization_id=org_a.id,
        )
    )
    assert success is False

    db_session.refresh(exec_rec_a)
    assert exec_rec_a.status == "FAILED"
    assert exec_rec_a.current_step == 0  # Zero steps executed
    assert "belongs to another organization" in (exec_rec_a.last_error or "")

    # Ensure foreign incident was NOT modified
    db_session.refresh(inc_b)
    assert inc_b.status == "OPEN"


def test_remediation_worker_blocks_when_incident_missing(db_session: Session):
    """RG-OBS-001 Test 3: Worker blocks execution when incident is missing."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    org = Organization(name="Worker Missing Inc Org", slug=f"wkrmissing-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-WKR-MISSING-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-WKR-MISSING",
        service_name="payment-gateway",
        remediation_plan_id="REM-WKR-MISSING",
        action_title="Restart Workers",
        status="APPROVED",
    )
    db_session.add(gov_req)
    db_session.commit()

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-WKR-MISSING-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id="INC-WKR-MISSING",
        remediation_plan_id="REM-WKR-MISSING",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    success = asyncio.run(
        process_remediation_execution_closed_loop(
            {}, exec_rec.id, str(org.id), db=db_session
        )
    )
    assert success is False

    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert "not found in organization" in (exec_rec.last_error or "")


def test_remediation_worker_blocks_when_incident_belongs_to_foreign_organization(db_session: Session):
    """RG-OBS-001 Test 4: Worker blocks execution when incident belongs to another organization."""
    import asyncio
    from app.workers.remediation_worker import process_remediation_execution_closed_loop

    org_a = Organization(name="Wkr Org A", slug=f"wkr-a-{uuid.uuid4().hex[:6]}")
    org_b = Organization(name="Wkr Org B", slug=f"wkr-b-{uuid.uuid4().hex[:6]}")
    db_session.add_all([org_a, org_b])
    db_session.commit()

    inc_b = IncidentRecord(
        id=f"INC-WKR-B-{uuid.uuid4().hex[:6]}",
        organization_id=org_b.id,
        title="Org B Incident",
        service_name="payment-gateway",
        severity="HIGH",
        status="OPEN",
    )
    db_session.add(inc_b)
    db_session.commit()

    gov_req_a = GovernanceApprovalRequest(
        id=f"REQ-WKR-CROSS-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        incident_id=inc_b.id,
        service_name="payment-gateway",
        remediation_plan_id="REM-WKR-CROSS",
        action_title="Restart Workers",
        status="APPROVED",
    )
    db_session.add(gov_req_a)
    db_session.commit()

    exec_rec_a = RemediationExecutionRecord(
        id=f"REM-EXEC-WKR-CROSS-{uuid.uuid4().hex[:6]}",
        organization_id=org_a.id,
        incident_id=inc_b.id,
        remediation_plan_id="REM-WKR-CROSS",
        governance_request_id=gov_req_a.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec_a)
    db_session.commit()

    success = asyncio.run(
        process_remediation_execution_closed_loop(
            {}, exec_rec_a.id, str(org_a.id), db=db_session
        )
    )
    assert success is False

    db_session.refresh(exec_rec_a)
    assert exec_rec_a.status == "FAILED"
    assert "belongs to another organization" in (exec_rec_a.last_error or "")

    # Ensure foreign incident in Org B remains OPEN and untouched
    db_session.refresh(inc_b)
    assert inc_b.status == "OPEN"


def test_remediation_executor_blocks_when_governance_and_execution_incident_mismatched(db_session: Session):
    """RG-OBS-001 Test 5: Executor blocks execution when governance approval incident does not match execution incident."""
    import asyncio

    org = Organization(name="Mismatch Inc Org", slug=f"mismatchinc-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    inc1 = IncidentRecord(
        id=f"INC-1-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        title="Incident 1",
        service_name="payment-gateway",
        status="OPEN",
    )
    inc2 = IncidentRecord(
        id=f"INC-2-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        title="Incident 2",
        service_name="payment-gateway",
        status="OPEN",
    )
    db_session.add_all([inc1, inc2])
    db_session.commit()

    # Governance approval is for inc1
    gov_req = GovernanceApprovalRequest(
        id=f"REQ-MISMATCH-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id=inc1.id,
        service_name="payment-gateway",
        remediation_plan_id="REM-MISMATCH",
        action_title="Restart Workers",
        status="APPROVED",
    )
    db_session.add(gov_req)
    db_session.commit()

    # Execution is for inc2, but attempts to attach inc1's approval
    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-MISMATCH-{uuid.uuid4().hex[:6]}",
        organization_id=org.id,
        incident_id=inc2.id,
        remediation_plan_id="REM-MISMATCH",
        governance_request_id=gov_req.id,
        status="PENDING",
        current_step=0,
        total_steps=3,
        step_details=DEFAULT_SIMULATED_STEPS,
    )
    db_session.add(exec_rec)
    db_session.commit()

    executor = RemediationExecutorService()
    success = asyncio.run(
        executor.execute_remediation(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org.id,
        )
    )
    assert success is False

    db_session.refresh(exec_rec)
    assert exec_rec.status == "FAILED"
    assert "does not match execution incident" in (exec_rec.last_error or "")

