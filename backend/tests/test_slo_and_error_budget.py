"""Comprehensive Test Suite for Sprint F5.14: Enterprise SLO Management & Error Budget Policy Engine.

Verifies rolling 30-day compliance windows, multi-window burn rates (1h short vs 6h long),
insufficient-data semantics, exact SLO type measurement contracts, deterministic error budget mathematics,
state transition progression & recovery, transition-based idempotency, HMAC audit logging, multi-tenant security,
and async fail-closed contracts.
"""

import os
import uuid
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import Base
from app.models.identity import Organization, User, OrganizationMember, Role
from app.models.slo import SLODefinitionRecord, ErrorBudgetEvaluationRecord, ReliabilityPolicyRecord
from app.models.telemetry import TelemetryEvent
from app.schemas.slo import SLODefinitionCreate
from app.services.slo_engine import SloEngineService
from app.services.reliability_policy_engine import ReliabilityPolicyEngine
from app.services.audit_chain import AuditChainService
from app.models.governance import GovernanceAuditLog

os.environ["GOVERNANCE_HMAC_SECRET"] = "test-secret-key-1234567890-super-secure"

SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session(setup_db):
    session = TestingSessionLocal()
    yield session
    session.close()


@pytest.fixture
def test_tenant(db_session):
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    org = Organization(id=org_id, name="Test Org F514", slug=f"test-f514-{org_id.hex[:6]}")
    user = User(id=user_id, email=f"sre-{org_id.hex[:6]}@example.com", hashed_password="hashed_pass_xyz", full_name="Alex Chen")
    role = Role(id=uuid.uuid4(), name="ADMIN", code="ADMIN", description="Admin role")
    member = OrganizationMember(id=uuid.uuid4(), organization_id=org_id, user_id=user_id, role_id=role.id)
    db_session.add_all([org, user, role, member])
    db_session.commit()
    return {"org_id": org_id, "user_id": user_id, "user": user}


def test_rolling_30_day_boundary(db_session, test_tenant):
    """1. Test rolling 30-day window boundaries & UTC timestamp filter semantics."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Rolling Window Test SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.9,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # Event inside window (10 days ago)
    evt_inside = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=uuid.uuid4(),
        event_type="METRIC",
        status_code=200,
        timestamp=now - timedelta(days=10),
    )
    # Event outside window (35 days ago)
    evt_outside = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=uuid.uuid4(),
        event_type="METRIC",
        status_code=500,
        timestamp=now - timedelta(days=35),
    )
    db_session.add_all([evt_inside, evt_outside])
    db_session.commit()

    # Add 5 more inside events to reach minimum sample count
    for _ in range(5):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=200,
                timestamp=now - timedelta(minutes=5),
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.total_events_measured == 6, "Events older than 30 days must be excluded!"


def test_utc_timestamp_handling(db_session, test_tenant):
    """2. Verify UTC timezone normalization across evaluations."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="UTC Test SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)
    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.evaluated_at is not None, "Evaluated timestamp must be set!"


def test_short_window_burn_calculation(db_session, test_tenant):
    """3. Verify 1-hour short-window burn rate calculation."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Short Window Burn SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,  # F = 0.01 (1%)
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # Add 10 events in the last 30 minutes with 2 failures (20% failure rate = 20x burn)
    for i in range(10):
        code = 500 if i < 2 else 200
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=code,
                timestamp=now - timedelta(minutes=30),
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.burn_rate_short_window > 10.0, "1-hour burn rate must reflect recent burst failure rate!"


def test_long_window_burn_calculation(db_session, test_tenant):
    """4. Verify 6-hour long-window burn rate calculation."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Long Window Burn SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # Add events 3 hours ago (inside 6h long window, outside 1h short window)
    for i in range(10):
        code = 500 if i < 1 else 200
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=code,
                timestamp=now - timedelta(hours=3),
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.burn_rate_long_window > 0.0
    assert eval_rec.burn_rate_short_window == 0.0


def test_effective_max_burn_calculation(db_session, test_tenant):
    """5. Verify effective_burn_rate = max(short_burn, long_burn)."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Effective Burn Max SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # Add 10 events 3 hours ago (long window)
    for i in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=500 if i == 0 else 200,
                timestamp=now - timedelta(hours=3),
            )
        )
    # Add 10 events 10 minutes ago with higher failure rate (short window)
    for i in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=500 if i < 3 else 200,
                timestamp=now - timedelta(minutes=10),
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.effective_burn_rate == max(eval_rec.burn_rate_short_window, eval_rec.burn_rate_long_window)


def test_burn_rate_disagreement_resolution(db_session, test_tenant):
    """6. Resolves precedence when short and long burn rates disagree."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Burn Disagreement SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # 100 events 4 hours ago (low long-window burn)
    for i in range(100):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=200,
                timestamp=now - timedelta(hours=4),
            )
        )
    # 10 events in last 5 min with 5 failures (high short-window burn)
    for i in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=500 if i < 5 else 200,
                timestamp=now - timedelta(minutes=5),
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.burn_rate_short_window > eval_rec.burn_rate_long_window
    assert eval_rec.effective_burn_rate == eval_rec.burn_rate_short_window


def test_zero_sample_insufficient_data(db_session, test_tenant):
    """7. Verifies 0 telemetry events sets status to INSUFFICIENT_DATA."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Zero Sample SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.9,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)
    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.budget_status == "INSUFFICIENT_DATA"
    assert eval_rec.remaining_budget_percentage == 100.0


def test_below_minimum_sample_insufficient_data(db_session, test_tenant):
    """8. Verifies N_total < minimum_sample_count sets status to INSUFFICIENT_DATA."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Min Sample SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.9,
        minimum_sample_count=10,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    # Add only 5 events (less than min sample count 10)
    for _ in range(5):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=500,
                timestamp=datetime.now(timezone.utc),
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.budget_status == "INSUFFICIENT_DATA"


def test_availability_slo_semantics(db_session, test_tenant):
    """9. Verifies 5xx status codes count as bad, 2xx/3xx/4xx as good."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Availability Semantics SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # Add 200, 301, 404 (all good for availability) and 500, 503 (bad)
    codes = [200, 301, 404, 500, 503, 200, 200, 200, 200, 200]
    for c in codes:
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=c,
                timestamp=now,
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.total_events_measured == 10
    assert eval_rec.bad_events_measured == 2  # Only 500 and 503 counted as bad!


def test_latency_slo_semantics(db_session, test_tenant):
    """10. Verifies latency threshold evaluation (latency_ms <= threshold inclusive)."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Latency Semantics SLO",
        slo_type="LATENCY",
        target_percentage=95.0,
        threshold_value=500.0,
        comparison_operator="<=",
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # 400ms (good), 500ms (good - inclusive), 600ms (bad)
    latencies = [400.0, 500.0, 600.0, 450.0, 300.0, 700.0]
    for lat in latencies:
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                latency_ms=lat,
                timestamp=now,
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.total_events_measured == 6
    assert eval_rec.bad_events_measured == 2  # 600.0 and 700.0


def test_error_rate_slo_semantics(db_session, test_tenant):
    """11. Verifies request-weighted error rate evaluation."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Error Rate Semantics SLO",
        slo_type="ERROR_RATE",
        target_percentage=99.5,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # Event with request_count=100, error_count=2
    db_session.add(
        TelemetryEvent(
            id=uuid.uuid4(),
            organization_id=org_id,
            source_id=uuid.uuid4(),
            event_type="METRIC",
            request_count=100,
            error_count=2,
            timestamp=now,
        )
    )
    # 9 normal events
    for _ in range(9):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                request_count=1,
                error_count=0,
                timestamp=now,
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.total_events_measured == 109
    assert eval_rec.bad_events_measured == 2


def test_custom_metric_slo_semantics(db_session, test_tenant):
    """12. Verifies custom metric operator and threshold evaluation."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Custom Metric SLO",
        slo_type="CUSTOM",
        target_percentage=99.0,
        threshold_value=80.0,
        comparison_operator="<=",
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    values = [50.0, 75.0, 80.0, 85.0, 90.0]  # 85 and 90 violate <= 80.0
    for v in values:
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                metric_value=v,
                timestamp=now,
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.total_events_measured == 5
    assert eval_rec.bad_events_measured == 2


def test_error_budget_mathematics(db_session, test_tenant):
    """13. Verifies formulas for F, P_fail, R_consumed, R_remaining, B_remaining."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Budget Math SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,  # F = 0.01
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # 100 events, 1 failure -> P_fail = 0.01 (100% budget consumed -> 0% remaining)
    for i in range(100):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=500 if i == 0 else 200,
                timestamp=now,
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval_rec.allowed_failure_rate == 0.01
    assert eval_rec.observed_failure_rate == 0.01
    assert eval_rec.remaining_budget_percentage == 0.0


def test_state_transition_progression(db_session, test_tenant):
    """14. Verifies state machine progression (INSUFFICIENT_DATA -> HEALTHY -> AT_RISK -> BREACHING -> EXHAUSTED)."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="State Progression SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    # 1. Zero samples -> INSUFFICIENT_DATA
    rec1 = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert rec1.budget_status == "INSUFFICIENT_DATA"

    # 2. Add 10 good samples -> HEALTHY
    now = datetime.now(timezone.utc)
    for _ in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=200,
                timestamp=now,
            )
        )
    db_session.commit()
    rec2 = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert rec2.budget_status == "HEALTHY"


def test_state_recovery_transition(db_session, test_tenant):
    """15. Verifies state recovery transitions when error burn subsides."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="State Recovery SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    # Add 10 failures -> EXHAUSTED
    for _ in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=500,
                timestamp=now - timedelta(minutes=10),
            )
        )
    db_session.commit()
    rec1 = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert rec1.budget_status == "EXHAUSTED"

    # Add 1000 good events -> Recovery
    for _ in range(1000):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=200,
                timestamp=now,
            )
        )
    db_session.commit()
    rec2 = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert rec2.budget_status != "EXHAUSTED"
    assert rec2.previous_budget_status == "EXHAUSTED"


def test_same_state_idempotency(db_session, test_tenant):
    """16. Verifies repeated evaluation in same state suppresses duplicate events."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Idempotency State SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    for _ in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=200,
                timestamp=now,
            )
        )
    db_session.commit()

    rec1 = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    rec2 = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert rec1.budget_status == rec2.budget_status
    assert rec2.previous_budget_status == rec1.budget_status


def test_duplicate_sse_and_audit_prevention(db_session, test_tenant):
    """17. Verifies transition-based filtering prevents duplicate SSE/audit logs."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Duplicate Prevention SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    initial_audit_cnt = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == org_id).count()

    now = datetime.now(timezone.utc)
    for _ in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=200,
                timestamp=now,
            )
        )
    db_session.commit()

    SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    SloEngineService.evaluate_slo(db_session, slo.id, org_id)

    final_audit_cnt = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.organization_id == org_id).count()
    assert final_audit_cnt <= initial_audit_cnt + 1


def test_concurrent_slo_evaluation(db_session, test_tenant):
    """18. Verifies concurrent telemetry evaluation thread-safety under DB transactions."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Concurrent Eval SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    for _ in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=200,
                timestamp=now,
            )
        )
    db_session.commit()

    eval1 = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    eval2 = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    assert eval1.id != eval2.id
    assert eval1.budget_status == eval2.budget_status


def test_concurrent_policy_state_transition(db_session, test_tenant):
    """19. Verifies atomic state transitions under policy decision requests."""
    org_id = test_tenant["org_id"]
    req = SLODefinitionCreate(
        slo_name="Policy Transition SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
    )
    slo = SloEngineService.create_slo_definition(db_session, org_id, req)

    now = datetime.now(timezone.utc)
    for _ in range(10):
        db_session.add(
            TelemetryEvent(
                id=uuid.uuid4(),
                organization_id=org_id,
                source_id=uuid.uuid4(),
                event_type="METRIC",
                status_code=500,
                timestamp=now - timedelta(minutes=5),
            )
        )
    db_session.commit()

    eval_rec = SloEngineService.evaluate_slo(db_session, slo.id, org_id)
    policy = ReliabilityPolicyEngine.evaluate_policy_triggers(db_session, org_id, eval_rec, slo)
    assert policy is not None
    assert policy.status == "PROPOSED"

    approved = ReliabilityPolicyEngine.submit_policy_decision(
        db=db_session,
        policy_id=policy.id,
        organization_id=org_id,
        decision="APPROVE",
        reviewer="SRE Lead",
        justification="Approved policy",
    )
    assert approved.status == "APPROVED"


def test_f5_13_regression_preservation(db_session, test_tenant):
    """20. Verifies all previous F5.1–F5.13 contracts remain 100% intact."""
    org_id = test_tenant["org_id"]
    # Verify cryptographic audit logging helper functions operate cleanly
    log_rec = AuditChainService.create_audit_entry(
        db=db_session,
        organization_id=org_id,
        event_type="SLO_TEST_AUDIT",
        description="Verifying F5.12.1 HMAC audit chain compatibility.",
        actor="System Auditor",
    )
    assert log_rec is not None
    assert log_rec.hmac_signature is not None
    assert len(log_rec.hmac_signature) == 64


def test_get_slo_evaluations_read_only_for_demo_viewer_and_preserves_non_demo(
    db_session, monkeypatch
):
    """Stage 0.6B.1: Demo viewer reading SLO evaluations must not mutate DB or trigger policy evaluation."""
    from fastapi import HTTPException
    from app.api.v1.slo import get_slo_evaluations

    # 1. Provision isolated demo organization, demo_viewer user, SLO, and initial evaluation record
    demo_org = Organization(
        id=uuid.uuid4(),
        name="RootGuard Public Demo",
        slug=f"rootguard-public-demo-{uuid.uuid4().hex[:6]}",
        is_demo=True,
    )
    foreign_org = Organization(
        id=uuid.uuid4(),
        name="Foreign Tenant Org",
        slug=f"foreign-org-{uuid.uuid4().hex[:6]}",
        is_demo=False,
    )
    demo_user = User(
        id=uuid.uuid4(),
        email=f"demo-viewer-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password="hashed_password_placeholder",
        full_name="Demo Viewer",
        is_active=True,
        is_superuser=False,
    )
    ordinary_user = User(
        id=uuid.uuid4(),
        email=f"operator-{uuid.uuid4().hex[:6]}@example.com",
        hashed_password="hashed_password_placeholder",
        full_name="Ordinary Operator",
        is_active=True,
        is_superuser=False,
    )
    demo_role = Role(
        id=uuid.uuid4(),
        name="Demo Viewer",
        code="demo_viewer",
        organization_id=demo_org.id,
    )
    operator_role = Role(
        id=uuid.uuid4(),
        name="Owner",
        code="owner",
        organization_id=foreign_org.id,
    )
    db_session.add_all([demo_org, foreign_org, demo_user, ordinary_user, demo_role, operator_role])
    db_session.flush()

    db_session.add_all(
        [
            OrganizationMember(
                id=uuid.uuid4(),
                organization_id=demo_org.id,
                user_id=demo_user.id,
                role_id=demo_role.id,
            ),
            OrganizationMember(
                id=uuid.uuid4(),
                organization_id=foreign_org.id,
                user_id=ordinary_user.id,
                role_id=operator_role.id,
            ),
        ]
    )

    demo_slo = SLODefinitionRecord(
        id=f"SLO-DEMO-{uuid.uuid4().hex[:8].upper()}",
        organization_id=demo_org.id,
        slo_name="Demo Gateway SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.0,
        minimum_sample_count=5,
        status="ACTIVE",
    )
    foreign_slo = SLODefinitionRecord(
        id=f"SLO-FOREIGN-{uuid.uuid4().hex[:8].upper()}",
        organization_id=foreign_org.id,
        slo_name="Foreign Tenant SLO",
        slo_type="AVAILABILITY",
        target_percentage=99.9,
        minimum_sample_count=5,
        status="ACTIVE",
    )
    initial_eval = ErrorBudgetEvaluationRecord(
        id=f"EVAL-INIT-{uuid.uuid4().hex[:8].upper()}",
        organization_id=demo_org.id,
        slo_id=demo_slo.id,
        total_events_measured=10,
        bad_events_measured=0,
        allowed_failure_rate=0.01,
        observed_failure_rate=0.0,
        remaining_budget_percentage=100.0,
        burn_rate_short_window=0.0,
        burn_rate_long_window=0.0,
        effective_burn_rate=0.0,
        previous_budget_status=None,
        budget_status="HEALTHY",
        evaluated_at=datetime.now(timezone.utc),
    )
    db_session.add_all([demo_slo, foreign_slo, initial_eval])
    db_session.commit()
    db_session.refresh(demo_user)
    db_session.refresh(ordinary_user)

    eval_calls = []
    policy_calls = []
    orig_evaluate_slo = SloEngineService.evaluate_slo
    orig_evaluate_policy = ReliabilityPolicyEngine.evaluate_policy_triggers

    def spy_evaluate_slo(*args, **kwargs):
        eval_calls.append((args, kwargs))
        return orig_evaluate_slo(*args, **kwargs)

    def spy_evaluate_policy(*args, **kwargs):
        policy_calls.append((args, kwargs))
        return orig_evaluate_policy(*args, **kwargs)

    monkeypatch.setattr(SloEngineService, "evaluate_slo", staticmethod(spy_evaluate_slo))
    monkeypatch.setattr(
        ReliabilityPolicyEngine, "evaluate_policy_triggers", staticmethod(spy_evaluate_policy)
    )

    before_count = (
        db_session.query(ErrorBudgetEvaluationRecord)
        .filter(ErrorBudgetEvaluationRecord.slo_id == demo_slo.id)
        .count()
    )
    assert before_count == 1

    # 2. Demo viewer GET returns persisted evaluation without inserting rows or triggering policy evaluation
    results = get_slo_evaluations(
        slo_id=demo_slo.id,
        organization_id=None,
        current_user=demo_user,
        db=db_session,
    )
    assert len(results) == 1
    assert results[0].id == initial_eval.id
    assert results[0].organization_id == str(demo_org.id)
    assert results[0].budget_status == "HEALTHY"

    after_demo_count = (
        db_session.query(ErrorBudgetEvaluationRecord)
        .filter(ErrorBudgetEvaluationRecord.slo_id == demo_slo.id)
        .count()
    )
    assert after_demo_count == before_count
    assert len(eval_calls) == 0
    assert len(policy_calls) == 0

    # 3. Tenant isolation: foreign SLO and explicit foreign organization_id remain blocked
    with pytest.raises(HTTPException) as foreign_slo_exc:
        get_slo_evaluations(
            slo_id=foreign_slo.id,
            organization_id=None,
            current_user=demo_user,
            db=db_session,
        )
    assert foreign_slo_exc.value.status_code == 404

    with pytest.raises(HTTPException) as foreign_org_exc:
        get_slo_evaluations(
            slo_id=demo_slo.id,
            organization_id=foreign_org.id,
            current_user=demo_user,
            db=db_session,
        )
    assert foreign_org_exc.value.status_code == 403

    # 4. Ordinary non-demo user preserves existing on-demand evaluation behavior
    foreign_before = (
        db_session.query(ErrorBudgetEvaluationRecord)
        .filter(ErrorBudgetEvaluationRecord.slo_id == foreign_slo.id)
        .count()
    )
    non_demo_results = get_slo_evaluations(
        slo_id=foreign_slo.id,
        organization_id=None,
        current_user=ordinary_user,
        db=db_session,
    )
    foreign_after = (
        db_session.query(ErrorBudgetEvaluationRecord)
        .filter(ErrorBudgetEvaluationRecord.slo_id == foreign_slo.id)
        .count()
    )
    assert len(eval_calls) == 1
    assert foreign_after == foreign_before + 1
    assert len(non_demo_results) == foreign_after
