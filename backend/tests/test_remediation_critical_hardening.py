"""Regression tests for Phase 1.20B Stage 1: Critical Remediation Integrity Hardening.

Covers:
1. Independent Post-Remediation Verification (zero metric overwriting, strict post-execution timestamp scoping,
   tenant and service isolation, missing telemetry UNVERIFIED handling, separation of execution success from recovery).
2. Remediation Planning Evidence Correlation (strict tenant isolation, service scoping, incident-relevant temporal window,
   trace correlation, zero unbounded historical fallback, honest unverified planning output).
"""

import uuid
from datetime import datetime, timezone, timedelta
import pytest
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.main import app
from app.api.deps import get_db, get_current_user
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.incident import IncidentRecord
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.remediation import RemediationExecutionRecord
from app.models.governance import GovernanceApprovalRequest
from app.models.telemetry import TelemetryEvent, TelemetrySource
from app.services.post_remediation_verifier import PostRemediationVerifierService
from app.services.remediation_executor import RemediationExecutorService


@pytest.fixture(autouse=True)
def mock_event_publishers(monkeypatch):
    """Intercept event publishing across AI and remediation to prevent Redis stalls."""
    from unittest.mock import AsyncMock
    mock_pub = AsyncMock(return_value="evt-mock-id")
    monkeypatch.setattr("app.services.event_publisher.EventPublisher.publish_event", mock_pub)
    monkeypatch.setattr("app.services.distributed_event_broker.DistributedEventBroker.publish_event", mock_pub)
    return mock_pub


@pytest.fixture
def remediation_test_env(db_session: Session):
    """Fixture providing isolated organization, user, service, and incident context."""
    org = Organization(name="Remediation Hardening Org", slug=f"rem-org-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.commit()

    user = User(
        email=f"rem_user_{uuid.uuid4().hex[:6]}@enterprise.io",
        full_name="Remediation Auditor",
        hashed_password="xyz",
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()

    role = Role(name="Owner", code="owner", organization_id=org.id)
    db_session.add(role)
    db_session.commit()

    mem = OrganizationMember(user_id=user.id, organization_id=org.id, role_id=role.id)
    db_session.add(mem)
    db_session.commit()
    db_session.refresh(user)

    project = Project(organization_id=org.id, name="remediation-project")
    db_session.add(project)
    db_session.commit()

    env = Environment(project_id=project.id, name="production", environment_type="PROD")
    db_session.add(env)
    db_session.commit()

    svc = Service(
        environment_id=env.id,
        name="checkout-service-rem",
        service_type="MICROSERVICE",
        health_status="HEALTHY",
    )
    db_session.add(svc)
    db_session.commit()
    db_session.refresh(svc)

    source = TelemetrySource(
        organization_id=org.id,
        name="Telemetry Ingest",
        source_type="CUSTOM_WEBHOOK",
        is_active=True,
    )
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    now = datetime.now(timezone.utc)
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:8].upper()}",
        organization_id=org.id,
        service_id=svc.id,
        service_name=svc.name,
        title="Checkout Latency Spike & Error Degradation",
        status="OPEN",
        severity="HIGH",
        p99_latency_ms=1850.0,
        error_rate=22.5,
        created_at=now - timedelta(minutes=5),
    )
    db_session.add(inc)
    db_session.commit()
    db_session.refresh(inc)

    return {
        "org": org,
        "user": user,
        "role": role,
        "service": svc,
        "source": source,
        "incident": inc,
    }


# ==============================================================================
# PART 1: POST-REMEDIATION VERIFICATION TESTS
# ==============================================================================

def test_executor_does_not_overwrite_incident_measurements_during_verification(db_session, remediation_test_env):
    """Verify that entering VERIFYING stage preserves original incident measurements without manufacturing recovery."""
    inc = remediation_test_env["incident"]
    org = remediation_test_env["org"]

    orig_p99 = inc.p99_latency_ms
    orig_err = inc.error_rate

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="rem-plan-01",
        action_title="Rate Limit Checkout",
        status="APPROVED",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="rem-plan-01",
        governance_request_id=gov_req.id,
        status="PENDING",
        total_steps=1,
        step_details=[{"step_number": 1, "name": "Simulated Step", "simulated_command": "echo 1"}],
    )
    db_session.add(exec_rec)
    db_session.commit()

    executor = RemediationExecutorService()
    import asyncio
    # Transition to VERIFYING without forcing score, then finalize with persisted degraded telemetry
    asyncio.run(executor.execute_remediation(db=db_session, execution_id=exec_rec.id, organization_id=org.id))
    db_session.refresh(inc)
    assert inc.p99_latency_ms == orig_p99
    assert inc.error_rate == orig_err

    svc = remediation_test_env["service"]
    source = remediation_test_env["source"]
    db_session.refresh(exec_rec)
    for idx in range(3):
        ts = exec_rec.verification_started_at + timedelta(seconds=idx + 1)
        db_session.add(
            TelemetryEvent(
                organization_id=org.id,
                source_id=source.id,
                service_id=svc.id,
                event_type="METRIC",
                metric_name="latency",
                latency_ms=1500.0,
                status_code=503,
                error_count=10,
                request_count=20,
                payload_json={"service_name": svc.name},
                timestamp=ts,
                created_at=ts,
            )
        )
    db_session.commit()
    asyncio.run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org.id,
            evaluated_at=exec_rec.verification_started_at + timedelta(seconds=5),
        )
    )

    db_session.refresh(inc)
    # Assert original measurements were NOT overwritten to 45.0 ms / 0.0% during execution/verification
    assert inc.p99_latency_ms == orig_p99
    assert inc.error_rate == orig_err


def test_only_telemetry_collected_after_execution_can_establish_recovery(db_session, remediation_test_env):
    """Verify that healthy telemetry emitted BEFORE execution start cannot verify recovery, while telemetry AFTER execution verifies recovery."""
    inc = remediation_test_env["incident"]
    org = remediation_test_env["org"]
    svc = remediation_test_env["service"]
    source = remediation_test_env["source"]

    exec_start = datetime.now(timezone.utc)

    # 1. Seed healthy telemetry with timestamp & created_at BEFORE execution start (stale/historical relative to execution)
    stale_ts = exec_start - timedelta(minutes=10)
    for idx in range(3):
        stale_event = TelemetryEvent(
            organization_id=org.id,
            source_id=source.id,
            service_id=svc.id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=25.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": svc.name},
            timestamp=stale_ts + timedelta(seconds=idx),
            created_at=stale_ts + timedelta(seconds=idx),
        )
        db_session.add(stale_event)
    db_session.commit()

    verifier = PostRemediationVerifierService()

    # Pre-execution telemetry alone must NOT verify recovery -> returns UNVERIFIED
    recovered, score, summary = verifier.verify_health(
        db=db_session,
        incident_id=inc.id,
        organization_id=org.id,
        execution_started_at=exec_start,
        evaluated_at=exec_start + timedelta(seconds=20),
    )
    assert recovered is False
    assert score == 0.0
    assert "UNVERIFIED" in summary

    # 2. Seed sufficient fresh healthy telemetry AFTER execution start (and <= evaluated_at)
    for idx in range(3):
        ts = exec_start + timedelta(seconds=5 + idx)
        fresh_event = TelemetryEvent(
            organization_id=org.id,
            source_id=source.id,
            service_id=svc.id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=30.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": svc.name},
            timestamp=ts,
            created_at=ts,
        )
        db_session.add(fresh_event)
    db_session.commit()

    # Post-execution telemetry successfully verifies recovery
    recovered_2, score_2, summary_2 = verifier.verify_health(
        db=db_session,
        incident_id=inc.id,
        organization_id=org.id,
        execution_started_at=exec_start,
        evaluated_at=exec_start + timedelta(seconds=20),
    )
    assert recovered_2 is True
    assert score_2 >= 80.0
    assert "VERIFIED" in summary_2


def test_cross_tenant_telemetry_cannot_influence_verification(db_session, remediation_test_env):
    """Verify that healthy telemetry belonging to another organization cannot verify recovery."""
    inc = remediation_test_env["incident"]
    org_a = remediation_test_env["org"]
    svc = remediation_test_env["service"]

    # Foreign organization Org B
    org_b = Organization(name="Foreign Org B", slug=f"foreign-org-{uuid.uuid4().hex[:6]}")
    db_session.add(org_b)
    db_session.commit()

    source_b = TelemetrySource(organization_id=org_b.id, name="Source B", source_type="CUSTOM_WEBHOOK", is_active=True)
    db_session.add(source_b)
    db_session.commit()

    exec_start = datetime.now(timezone.utc)

    # Seed healthy telemetry in Org B after execution start
    foreign_event = TelemetryEvent(
        organization_id=org_b.id,
        source_id=source_b.id,
        service_id=svc.id,
        event_type="METRIC",
        metric_name="latency",
        latency_ms=20.0,
        status_code=200,
        error_count=0,
        payload_json={"service_name": svc.name},
        timestamp=exec_start + timedelta(seconds=10),
    )
    db_session.add(foreign_event)
    db_session.commit()

    verifier = PostRemediationVerifierService()
    recovered, score, summary = verifier.verify_health(
        db=db_session,
        incident_id=inc.id,
        organization_id=org_a.id,
        execution_started_at=exec_start,
    )
    # Org B's telemetry must NOT bleed into Org A's verification
    assert recovered is False
    assert score == 0.0
    assert "UNVERIFIED" in summary


def test_cross_service_telemetry_cannot_establish_recovery_for_wrong_service(db_session, remediation_test_env):
    """Verify that healthy telemetry from a different service in the same organization cannot verify recovery."""
    inc = remediation_test_env["incident"]
    org = remediation_test_env["org"]
    svc = remediation_test_env["service"]
    source = remediation_test_env["source"]

    # Different service in the same org
    other_svc = Service(environment_id=svc.environment_id, name="unrelated-inventory-service", service_type="MICROSERVICE")
    db_session.add(other_svc)
    db_session.commit()

    exec_start = datetime.now(timezone.utc)

    # Seed healthy telemetry for other_svc after execution start
    other_event = TelemetryEvent(
        organization_id=org.id,
        source_id=source.id,
        service_id=other_svc.id,
        event_type="METRIC",
        metric_name="latency",
        latency_ms=25.0,
        status_code=200,
        error_count=0,
        payload_json={"service_name": other_svc.name},
        timestamp=exec_start + timedelta(seconds=10),
    )
    db_session.add(other_event)
    db_session.commit()

    verifier = PostRemediationVerifierService()
    recovered, score, summary = verifier.verify_health(
        db=db_session,
        incident_id=inc.id,
        organization_id=org.id,
        execution_started_at=exec_start,
    )
    # other_svc telemetry must NOT verify recovery for inc.service_name (checkout-service-rem)
    assert recovered is False
    assert score == 0.0
    assert "UNVERIFIED" in summary


def test_missing_or_stale_telemetry_produces_unverified(db_session, remediation_test_env):
    """Verify that when no telemetry exists after execution start, verification explicitly returns UNVERIFIED."""
    inc = remediation_test_env["incident"]
    org = remediation_test_env["org"]

    verifier = PostRemediationVerifierService()
    recovered, score, summary = verifier.verify_health(
        db=db_session,
        incident_id=inc.id,
        organization_id=org.id,
        execution_started_at=datetime.now(timezone.utc),
    )
    assert recovered is False
    assert score == 0.0
    assert "UNVERIFIED" in summary


def test_execution_success_alone_does_not_imply_recovery(db_session, remediation_test_env):
    """Verify that even when execution steps complete 100%, if fresh telemetry shows persistent degradation, recovery fails and triggers rollback."""
    inc = remediation_test_env["incident"]
    org = remediation_test_env["org"]
    svc = remediation_test_env["service"]
    source = remediation_test_env["source"]

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="rem-plan-02",
        action_title="Restart Service Pods",
        status="APPROVED",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="rem-plan-02",
        governance_request_id=gov_req.id,
        status="PENDING",
        total_steps=1,
        step_details=[{"step_number": 1, "name": "Rolling Restart", "simulated_command": "kubectl rollout"}],
    )
    db_session.add(exec_rec)
    db_session.commit()

    executor = RemediationExecutorService()
    import asyncio
    # Step 1: Execute steps -> enters active VERIFYING window (not finalized while telemetry is absent)
    initial_ok = asyncio.run(executor.execute_remediation(db=db_session, execution_id=exec_rec.id, organization_id=org.id))
    assert initial_ok is False
    db_session.refresh(exec_rec)
    assert exec_rec.status == "VERIFYING"
    assert exec_rec.verification_started_at is not None

    # Step 2: Seed sufficient persistent high latency and 5xx errors arriving inside verification window
    for idx in range(3):
        post_ts = exec_rec.verification_started_at + timedelta(seconds=10 + idx)
        failing_event = TelemetryEvent(
            organization_id=org.id,
            source_id=source.id,
            service_id=svc.id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=2500.0,
            status_code=503,
            error_count=10,
            request_count=20,
            payload_json={"service_name": svc.name},
            timestamp=post_ts,
            created_at=post_ts,
        )
        db_session.add(failing_event)
    db_session.commit()

    decision = asyncio.run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org.id,
            evaluated_at=exec_rec.verification_started_at + timedelta(seconds=20),
        )
    )

    # Execution must fail recovery and trigger rollback
    assert decision.outcome.value == "VERIFIED_FAIL"
    db_session.refresh(exec_rec)
    db_session.refresh(inc)

    assert exec_rec.status == "FAILED_ROLLBACK"
    assert exec_rec.health_verification_status == "FAILED"
    assert inc.status == "ESCALATED_MANUAL_INTERVENTION"


def test_genuine_fresh_recovery_telemetry_establishes_verified_recovery(db_session, remediation_test_env):
    """Verify that when genuine healthy telemetry arrives post-execution, verification passes and incident is marked RESOLVED."""
    inc = remediation_test_env["incident"]
    org = remediation_test_env["org"]
    svc = remediation_test_env["service"]
    source = remediation_test_env["source"]

    gov_req = GovernanceApprovalRequest(
        id=f"REQ-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="rem-plan-03",
        action_title="Scale Pod Replicas",
        status="APPROVED",
    )
    db_session.add(gov_req)

    exec_rec = RemediationExecutionRecord(
        id=f"REM-EXEC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="rem-plan-03",
        governance_request_id=gov_req.id,
        status="PENDING",
        total_steps=1,
        step_details=[{"step_number": 1, "name": "Scale Deployment", "simulated_command": "kubectl scale"}],
    )
    db_session.add(exec_rec)
    db_session.commit()

    executor = RemediationExecutorService()
    import asyncio
    initial_ok = asyncio.run(executor.execute_remediation(db=db_session, execution_id=exec_rec.id, organization_id=org.id))
    assert initial_ok is False
    db_session.refresh(exec_rec)
    assert exec_rec.status == "VERIFYING"

    # Seed sufficient healthy recovery telemetry strictly within [verification_started_at, verification_deadline_at]
    for idx in range(3):
        post_ts = exec_rec.verification_started_at + timedelta(seconds=10 + idx)
        healthy_event = TelemetryEvent(
            organization_id=org.id,
            source_id=source.id,
            service_id=svc.id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=40.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": svc.name},
            timestamp=post_ts,
            created_at=post_ts,
        )
        db_session.add(healthy_event)
    db_session.commit()

    decision = asyncio.run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=exec_rec.id,
            organization_id=org.id,
            evaluated_at=exec_rec.verification_started_at + timedelta(seconds=15),
        )
    )

    assert decision.outcome.value == "VERIFIED_PASS"
    db_session.refresh(exec_rec)
    db_session.refresh(inc)

    assert exec_rec.status == "SUCCESS"
    assert exec_rec.health_verification_status == "PASSED"
    assert exec_rec.health_score_post >= 80.0
    assert inc.status == "RESOLVED"


# ==============================================================================
# PART 2: REMEDIATION PLANNING EVIDENCE CORRELATION TESTS
# ==============================================================================

def test_remediation_planning_includes_relevant_incident_window_telemetry(db_session, remediation_test_env, client):
    """Verify that /remediation/plan includes telemetry within [created_at - 15m, created_at + 5m] for the incident service."""
    inc = remediation_test_env["incident"]
    user = remediation_test_env["user"]
    org = remediation_test_env["org"]
    svc = remediation_test_env["service"]
    source = remediation_test_env["source"]

    # Telemetry 3 minutes before incident creation
    event = TelemetryEvent(
        organization_id=org.id,
        source_id=source.id,
        service_id=svc.id,
        event_type="METRIC",
        metric_name="http_request_latency",
        latency_ms=1800.0,
        status_code=500,
        error_count=10,
        payload_json={"service_name": svc.name},
        timestamp=inc.created_at - timedelta(minutes=3),
    )
    db_session.add(event)
    db_session.commit()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db_session

    try:
        res = client.post("/api/v1/ai/remediation/plan", json={"incident_id": inc.id, "service_name": svc.name})
        assert res.status_code == 200
        data = res.json()

        assert data["incident_id"] == inc.id
        assert data["overall_plan_confidence"] > 0.0
        assert data["matched_playbook"]["category"] != "UNKNOWN"
        assert len(data["immediate_actions"]) > 0
    finally:
        app.dependency_overrides.clear()


def test_remediation_planning_excludes_old_unrelated_telemetry(db_session, remediation_test_env, client):
    """Verify that /remediation/plan excludes historical telemetry from 2 days prior."""
    inc = remediation_test_env["incident"]
    user = remediation_test_env["user"]
    org = remediation_test_env["org"]
    svc = remediation_test_env["service"]
    source = remediation_test_env["source"]

    # Telemetry from 48 hours prior
    old_event = TelemetryEvent(
        organization_id=org.id,
        source_id=source.id,
        service_id=svc.id,
        event_type="METRIC",
        metric_name="http_request_latency",
        latency_ms=4500.0,
        status_code=500,
        error_count=100,
        payload_json={"service_name": svc.name},
        timestamp=inc.created_at - timedelta(days=2),
    )
    db_session.add(old_event)
    db_session.commit()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db_session

    try:
        res = client.post("/api/v1/ai/remediation/plan", json={"incident_id": inc.id, "service_name": svc.name})
        assert res.status_code == 200
        data = res.json()

        # Because the only telemetry is outside the window, evidence is empty -> honest UNKNOWN fallback
        assert data["overall_plan_confidence"] == 0.0
        assert data["execution_mode"] == "MANUAL_ESCALATION"
        assert data["matched_playbook"]["category"] == "UNKNOWN"
        assert "No telemetry evidence recorded" in data["matched_playbook"]["rationale"]
    finally:
        app.dependency_overrides.clear()


def test_remediation_planning_excludes_cross_service_and_cross_tenant_evidence(db_session, remediation_test_env, client):
    """Verify that /remediation/plan excludes foreign tenant events and other service events occurring at the same time."""
    inc = remediation_test_env["incident"]
    user = remediation_test_env["user"]
    org_a = remediation_test_env["org"]

    # Foreign Org B with errors at the exact same timestamp
    org_b = Organization(name="Org B Planning", slug=f"org-b-plan-{uuid.uuid4().hex[:6]}")
    db_session.add(org_b)
    db_session.commit()

    source_b = TelemetrySource(organization_id=org_b.id, name="Source B", source_type="CUSTOM_WEBHOOK", is_active=True)
    db_session.add(source_b)
    db_session.commit()

    foreign_event = TelemetryEvent(
        organization_id=org_b.id,
        source_id=source_b.id,
        event_type="METRIC",
        metric_name="error_rate",
        latency_ms=2000.0,
        status_code=500,
        error_count=20,
        timestamp=inc.created_at - timedelta(minutes=2),
    )
    db_session.add(foreign_event)
    db_session.commit()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db_session

    try:
        res = client.post("/api/v1/ai/remediation/plan", json={"incident_id": inc.id, "service_name": inc.service_name})
        assert res.status_code == 200
        data = res.json()

        # Org B's events must not contaminate Org A's plan
        assert data["overall_plan_confidence"] == 0.0
        assert data["matched_playbook"]["category"] == "UNKNOWN"
    finally:
        app.dependency_overrides.clear()


def test_remediation_planning_missing_evidence_does_not_trigger_unbounded_fallback(db_session, remediation_test_env, client):
    """Verify that when the target service has no telemetry in the window, other services' historical events in the same org are NOT selected."""
    inc = remediation_test_env["incident"]
    user = remediation_test_env["user"]
    org = remediation_test_env["org"]
    source = remediation_test_env["source"]

    # Historical event for database-cluster from 3 days ago in the same org
    hist_event = TelemetryEvent(
        organization_id=org.id,
        source_id=source.id,
        event_type="METRIC",
        metric_name="db_connection_pool_exhaustion",
        latency_ms=5000.0,
        status_code=500,
        error_count=100,
        payload_json={"service_name": "database-cluster"},
        timestamp=inc.created_at - timedelta(days=3),
    )
    db_session.add(hist_event)
    db_session.commit()

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db_session

    try:
        res = client.post("/api/v1/ai/remediation/plan", json={"incident_id": inc.id, "service_name": inc.service_name})
        assert res.status_code == 200
        data = res.json()

        # Must NOT fall back to database-cluster's historical event
        assert data["matched_playbook"]["category"] == "UNKNOWN"
        assert "Connection Pool" not in data["matched_playbook"]["title"]
        assert data["overall_plan_confidence"] == 0.0
    finally:
        app.dependency_overrides.clear()


def test_remediation_planning_empty_evidence_produces_honest_unverified_result(db_session, remediation_test_env, client):
    """Verify that an incident with zero telemetry produces an honest unverified diagnostic plan."""
    inc = remediation_test_env["incident"]
    user = remediation_test_env["user"]

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db_session

    try:
        res = client.post("/api/v1/ai/remediation/plan", json={"incident_id": inc.id, "service_name": inc.service_name})
        assert res.status_code == 200
        data = res.json()

        assert data["overall_plan_confidence"] == 0.0
        assert data["execution_mode"] == "MANUAL_ESCALATION"
        assert data["matched_playbook"]["category"] == "UNKNOWN"
        assert "Diagnostic Observation" in data["matched_playbook"]["title"]
        assert len(data["immediate_actions"]) > 0
    finally:
        app.dependency_overrides.clear()
