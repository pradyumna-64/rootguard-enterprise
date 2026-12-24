"""Stage 1A.2.2 corrective hardening regression tests for verification evaluator & finalizer."""

import asyncio
from datetime import datetime, timedelta, timezone
import inspect
import os
import threading
from types import SimpleNamespace
import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.governance import GovernanceApprovalRequest, GovernanceAuditLog
from app.models.identity import Organization
from app.models.incident import IncidentRecord
from app.models.project_management import Environment, Project, Service
from app.models.remediation import RemediationExecutionRecord
from app.models.telemetry import TelemetryEvent, TelemetrySource
from app.services.audit_chain import AuditChainService
from app.services.distributed_event_broker import DistributedEventBroker
from app.services.post_remediation_verifier import (
    PostRemediationVerifierService,
    VerificationOutcome,
)
from app.services.remediation_executor import RemediationExecutorService
from app.services.task_queue import TaskQueueService
from app.workers.remediation_worker import process_remediation_execution_closed_loop


def _run(coro):
    return asyncio.run(coro)


def _seed_verifying_context(db_session, *, window_seconds: int = 120, include_service: bool = True):
    org = Organization(name="Verifier Org", slug=f"ver-org-{uuid.uuid4().hex[:6]}")
    db_session.add(org)
    db_session.flush()

    proj = Project(name="Core", organization_id=org.id)
    db_session.add(proj)
    db_session.flush()

    env = Environment(name="prod", project_id=proj.id)
    db_session.add(env)
    db_session.flush()

    svc = Service(name="payment-gateway", environment_id=env.id, health_status="DEGRADED")
    other_svc = Service(name="payment-gateway-billing", environment_id=env.id, health_status="HEALTHY")
    db_session.add_all([svc, other_svc])
    db_session.flush()

    source = TelemetrySource(
        organization_id=org.id,
        name="otlp-source",
        source_type="OTLP",
        is_active=True,
    )
    db_session.add(source)
    db_session.flush()

    t_base = datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)
    inc = IncidentRecord(
        id=f"INC-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        service_id=svc.id if include_service else None,
        service_name=svc.name,
        title="Payment Latency Degradation",
        severity="HIGH",
        status="OPEN",
        created_at=t_base - timedelta(minutes=5),
    )
    gov = GovernanceApprovalRequest(
        id=f"GOV-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        service_name=svc.name,
        remediation_plan_id="PLAN-VER-1",
        action_title="Restart payment pool",
        status="APPROVED",
    )
    exec_rec = RemediationExecutionRecord(
        id=f"REM-{uuid.uuid4().hex[:6].upper()}",
        organization_id=org.id,
        incident_id=inc.id,
        remediation_plan_id="PLAN-VER-1",
        governance_request_id=gov.id,
        status="PENDING",
        total_steps=1,
        step_details=[{"step_number": 1, "name": "Scale Pool", "simulated_command": "echo ok"}],
        started_at=t_base,
    )
    db_session.add_all([inc, gov, exec_rec])
    db_session.commit()

    return {
        "org": org,
        "svc": svc,
        "other_svc": other_svc,
        "source": source,
        "inc": inc,
        "gov": gov,
        "exec": exec_rec,
        "t_base": t_base,
        "window_seconds": window_seconds,
    }


def _spy_sse(monkeypatch):
    events = []
    events_lock = threading.Lock()

    async def _fake_publish(self, envelope):
        with events_lock:
            events.append((envelope.eventType, envelope.payload))
            return f"stream-{len(events)}"

    monkeypatch.setattr(DistributedEventBroker, "publish_event", _fake_publish)
    return events


def _transition_to_verifying(db_session, ctx, *, start_at: datetime, window_seconds: int = 120):
    exec_rec = ctx["exec"]
    inc = ctx["inc"]
    exec_rec.status = "VERIFYING"
    exec_rec.health_verification_status = "PENDING"
    exec_rec.current_step = exec_rec.total_steps
    exec_rec.verification_started_at = start_at
    exec_rec.verification_deadline_at = start_at + timedelta(seconds=window_seconds)
    inc.status = "VERIFYING"
    db_session.commit()
    return start_at, exec_rec.verification_deadline_at


def _add_healthy_samples(
    db_session,
    ctx,
    *,
    start_at: datetime,
    count: int = 3,
    request_count: int = 1,
    error_count: int = 0,
    latency_ms: float = 35.0,
    status_code: int = 200,
    include_service_id: bool = True,
):
    for idx in range(count):
        ts = start_at + timedelta(seconds=10 + idx)
        db_session.add(
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id if include_service_id else None,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=latency_ms,
                status_code=status_code,
                error_count=error_count,
                request_count=request_count,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=ts,
                created_at=ts,
            )
        )
    db_session.commit()


def test_fresh_healthy_telemetry_verifies_pass_and_resolves_incident(monkeypatch, db_session):
    ctx = _seed_verifying_context(db_session)
    events = _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    _transition_to_verifying(db_session, ctx, start_at=start_at)
    _add_healthy_samples(db_session, ctx, start_at=start_at, count=3, latency_ms=35.0)

    executor = RemediationExecutorService()
    decision = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=20),
        )
    )
    assert decision.outcome == VerificationOutcome.VERIFIED_PASS
    assert decision.sample_count == 3
    assert decision.total_requests == 3
    assert decision.health_score is not None and decision.health_score >= 80.0

    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "SUCCESS"
    assert ctx["exec"].health_verification_status == "PASSED"
    assert ctx["exec"].health_score_post >= 80.0
    assert ctx["exec"].completed_at is not None
    assert ctx["inc"].status == "RESOLVED"
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert len(events) == 2


def test_fresh_degraded_telemetry_triggers_failed_rollback_and_escalates(monkeypatch, db_session):
    ctx = _seed_verifying_context(db_session)
    events = _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    _transition_to_verifying(db_session, ctx, start_at=start_at)

    for idx in range(3):
        ts = start_at + timedelta(seconds=10 + idx)
        db_session.add(
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=2200.0,
                status_code=503,
                error_count=10,
                request_count=20,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=ts,
                created_at=ts,
            )
        )
    db_session.commit()

    executor = RemediationExecutorService()
    decision = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=15),
        )
    )
    assert decision.outcome == VerificationOutcome.VERIFIED_FAIL
    assert decision.health_score is not None and decision.health_score < 80.0

    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "FAILED_ROLLBACK"
    assert ctx["exec"].health_verification_status == "FAILED"
    assert "[SIMULATED ROLLBACK EXECUTED]" in (ctx["exec"].execution_logs or "")
    assert ctx["inc"].status == "ESCALATED_MANUAL_INTERVENTION"
    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == ctx["inc"].id).all()
    assert [a.event_type for a in audits] == ["REMEDIATION_HEALTH_VERIFICATION_FAILED"]
    assert len(events) == 2


def test_no_telemetry_before_and_after_deadline(monkeypatch, db_session):
    ctx = _seed_verifying_context(db_session)
    events = _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    _, deadline = _transition_to_verifying(db_session, ctx, start_at=start_at)

    executor = RemediationExecutorService()
    pending = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=30),
        )
    )
    assert pending.outcome == VerificationOutcome.UNVERIFIED_PENDING
    assert pending.health_score is None
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "VERIFYING"
    assert ctx["exec"].health_verification_status == "PENDING"
    assert ctx["exec"].completed_at is None
    assert ctx["inc"].status == "VERIFYING"
    assert db_session.query(GovernanceAuditLog).count() == 0
    assert events == []

    timed_out = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=deadline + timedelta(seconds=1),
        )
    )
    assert timed_out.outcome == VerificationOutcome.UNVERIFIED_TIMEOUT
    assert timed_out.health_score is None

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


def test_timestamp_integrity_rejects_future_client_late_server_missing_and_out_of_window(
    monkeypatch, db_session
):
    ctx = _seed_verifying_context(db_session)
    _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=30)
    _, deadline = _transition_to_verifying(db_session, ctx, start_at=start_at)
    eval_at = start_at + timedelta(seconds=40)

    # 1. Pre-start stale client timestamp ingested inside window
    # 2. Pre-start server created_at with in-window client timestamp
    # 3. Server created_at inside window, future client timestamp (> evaluated_at, before deadline)
    # 4. Client timestamp inside window, server created_at after deadline
    # 5. Both timestamps after deadline
    # 6. Wrong service with target service substring in metric_name
    db_session.add_all(
        [
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="latency",
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=start_at - timedelta(seconds=10),
                created_at=start_at + timedelta(seconds=5),
            ),
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="latency",
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=start_at + timedelta(seconds=10),
                created_at=start_at - timedelta(seconds=2),
            ),
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="latency",
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=eval_at + timedelta(seconds=20),
                created_at=start_at + timedelta(seconds=10),
            ),
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="latency",
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=start_at + timedelta(seconds=15),
                created_at=deadline + timedelta(seconds=5),
            ),
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="latency",
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=deadline + timedelta(seconds=5),
                created_at=deadline + timedelta(seconds=5),
            ),
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["other_svc"].id,
                event_type="METRIC",
                metric_name="payment-gateway_proxy_latency",
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=1,
                payload_json={"service_name": ctx["other_svc"].name},
                timestamp=start_at + timedelta(seconds=20),
                created_at=start_at + timedelta(seconds=20),
            ),
        ]
    )
    db_session.commit()

    executor = RemediationExecutorService()
    active_decision = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=eval_at,
        )
    )
    assert active_decision.outcome == VerificationOutcome.UNVERIFIED_PENDING
    assert active_decision.sample_count == 0

    # Also verify missing created_at or missing timestamp are strictly excluded
    verifier = PostRemediationVerifierService()
    monkeypatch.setattr(
        verifier,
        "_load_target_service_events",
        lambda **_kwargs: [
            SimpleNamespace(
                id="missing-created",
                service_id=ctx["svc"].id,
                payload_json={"service_name": ctx["svc"].name},
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=1,
                created_at=None,
                timestamp=start_at + timedelta(seconds=10),
            ),
            SimpleNamespace(
                id="missing-ts",
                service_id=ctx["svc"].id,
                payload_json={"service_name": ctx["svc"].name},
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=1,
                created_at=start_at + timedelta(seconds=10),
                timestamp=None,
            ),
        ],
    )
    missing_decision = verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=eval_at,
    )
    assert missing_decision.outcome == VerificationOutcome.UNVERIFIED_PENDING
    assert missing_decision.sample_count == 0

    expired_decision = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=deadline + timedelta(seconds=10),
        )
    )
    assert expired_decision.outcome == VerificationOutcome.UNVERIFIED_TIMEOUT
    db_session.refresh(ctx["exec"])
    assert ctx["exec"].status == "FAILED"
    assert ctx["exec"].health_verification_status == "UNVERIFIED"


def test_request_weighted_error_rate_and_no_status_double_counting(db_session):
    ctx = _seed_verifying_context(db_session)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    deadline = start_at + timedelta(seconds=120)

    # Case 1: 3 errors in 100 requests + status_code=500 must NOT double-count HTTP status
    ev_100 = TelemetryEvent(
        organization_id=ctx["org"].id,
        source_id=ctx["source"].id,
        service_id=ctx["svc"].id,
        event_type="METRIC",
        metric_name="http_latency",
        latency_ms=20.0,
        status_code=500,
        error_count=3,
        request_count=100,
        payload_json={"service_name": ctx["svc"].name},
        timestamp=start_at + timedelta(seconds=10),
        created_at=start_at + timedelta(seconds=10),
    )
    db_session.add(ev_100)
    db_session.commit()

    single_bucket_verifier = PostRemediationVerifierService(min_samples=1, min_request_volume=1)
    sample_score, sample_healthy = single_bucket_verifier._classify_and_score_sample(ev_100)
    assert pytest.approx(sample_score, rel=1e-4) == 93.6
    assert sample_healthy is True

    res_100 = single_bucket_verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=start_at + timedelta(seconds=15),
    )
    assert res_100.outcome == VerificationOutcome.VERIFIED_PASS
    assert pytest.approx(res_100.error_rate, rel=1e-4) == 3.0
    assert pytest.approx(res_100.health_score, rel=1e-4) == 93.6
    assert res_100.total_requests == 100

    # Case 2: Multiple aggregate events with different request volumes (total 1000 req, 6 errs -> 0.6%)
    db_session.query(TelemetryEvent).delete()
    db_session.add_all(
        [
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=20.0,
                status_code=200,
                error_count=5,
                request_count=100,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=start_at + timedelta(seconds=10),
                created_at=start_at + timedelta(seconds=10),
            ),
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=20.0,
                status_code=200,
                error_count=1,
                request_count=50,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=start_at + timedelta(seconds=11),
                created_at=start_at + timedelta(seconds=11),
            ),
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=20.0,
                status_code=200,
                error_count=0,
                request_count=850,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=start_at + timedelta(seconds=12),
                created_at=start_at + timedelta(seconds=12),
            ),
        ]
    )
    db_session.commit()

    default_verifier = PostRemediationVerifierService()
    res_multi = default_verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=start_at + timedelta(seconds=20),
    )
    assert res_multi.outcome == VerificationOutcome.VERIFIED_PASS
    assert res_multi.sample_count == 3
    assert res_multi.total_requests == 1000
    assert pytest.approx(res_multi.error_rate, rel=1e-4) == 0.6

    # Case 3: 1 error in 1 request
    db_session.query(TelemetryEvent).delete()
    db_session.add(
        TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["source"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="http_latency",
            latency_ms=50.0,
            status_code=500,
            error_count=1,
            request_count=1,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=start_at + timedelta(seconds=10),
            created_at=start_at + timedelta(seconds=10),
        )
    )
    db_session.commit()
    res_1_of_1 = single_bucket_verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=start_at + timedelta(seconds=15),
    )
    assert res_1_of_1.outcome == VerificationOutcome.VERIFIED_FAIL
    assert pytest.approx(res_1_of_1.error_rate, rel=1e-4) == 100.0

    # Case 4: HTTP status fallback when aggregate counters are absent
    db_session.query(TelemetryEvent).delete()
    for idx in range(3):
        ts = start_at + timedelta(seconds=10 + idx)
        db_session.add(
            TelemetryEvent(
                organization_id=ctx["org"].id,
                source_id=ctx["source"].id,
                service_id=ctx["svc"].id,
                event_type="METRIC",
                metric_name="http_latency",
                latency_ms=50.0,
                status_code=503,
                error_count=None,
                request_count=None,
                payload_json={"service_name": ctx["svc"].name},
                timestamp=ts,
                created_at=ts,
            )
        )
    db_session.commit()
    res_fallback = default_verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=start_at + timedelta(seconds=20),
    )
    assert res_fallback.outcome == VerificationOutcome.VERIFIED_FAIL
    assert pytest.approx(res_fallback.error_rate, rel=1e-4) == 100.0


def test_malformed_counters_never_convert_into_healthy_evidence(db_session):
    ctx = _seed_verifying_context(db_session)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    deadline = start_at + timedelta(seconds=120)

    # Seed 3 valid healthy samples PLUS malformed counter combinations
    _add_healthy_samples(db_session, ctx, start_at=start_at, count=3)
    bad_events = [
        TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["source"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="http_latency",
            latency_ms=10.0,
            status_code=200,
            error_count=25,
            request_count=10,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=start_at + timedelta(seconds=20),
            created_at=start_at + timedelta(seconds=20),
        ),
        TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["source"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="http_latency",
            latency_ms=10.0,
            status_code=200,
            error_count=0,
            request_count=0,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=start_at + timedelta(seconds=21),
            created_at=start_at + timedelta(seconds=21),
        ),
        TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["source"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="http_latency",
            latency_ms=10.0,
            status_code=200,
            error_count=-1,
            request_count=5,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=start_at + timedelta(seconds=22),
            created_at=start_at + timedelta(seconds=22),
        ),
    ]
    db_session.add_all(bad_events)
    db_session.commit()

    verifier = PostRemediationVerifierService()
    for bad in bad_events:
        score, healthy = verifier._classify_and_score_sample(bad)
        assert score == 0.0
        assert healthy is False

    active = verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=start_at + timedelta(seconds=30),
    )
    assert active.outcome == VerificationOutcome.UNVERIFIED_PENDING
    assert active.health_score is None
    assert active.malformed_count == 3

    expired = verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=deadline + timedelta(seconds=1),
    )
    assert expired.outcome == VerificationOutcome.UNVERIFIED_TIMEOUT
    assert expired.health_score is None
    assert "Malformed telemetry counters" in expired.summary


def test_single_healthy_event_and_insufficient_volume_cannot_resolve(monkeypatch, db_session):
    ctx = _seed_verifying_context(db_session)
    _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    _, deadline = _transition_to_verifying(db_session, ctx, start_at=start_at)

    # Even a single healthy bucket carrying request_count=100 fails min_samples=3
    _add_healthy_samples(db_session, ctx, start_at=start_at, count=1, request_count=100)

    executor = RemediationExecutorService()
    pending = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=20),
        )
    )
    assert pending.outcome == VerificationOutcome.UNVERIFIED_PENDING
    assert pending.sample_count == 1
    assert pending.total_requests == 100
    db_session.refresh(ctx["inc"])
    assert ctx["inc"].status == "VERIFYING"

    # Also validate min_request_volume threshold blocks 3 low-volume samples when volume floor is higher
    high_vol_verifier = PostRemediationVerifierService(min_samples=3, min_request_volume=50)
    _add_healthy_samples(db_session, ctx, start_at=start_at + timedelta(seconds=20), count=3, request_count=5)
    # Remove the 100-req row so only 3 events x 5 req = 15 requests remain
    first_row = db_session.query(TelemetryEvent).order_by(TelemetryEvent.created_at.asc()).first()
    db_session.delete(first_row)
    db_session.commit()

    low_vol_pending = high_vol_verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=start_at + timedelta(seconds=40),
    )
    assert low_vol_pending.outcome == VerificationOutcome.UNVERIFIED_PENDING
    assert low_vol_pending.sample_count == 3
    assert low_vol_pending.total_requests == 15

    low_vol_expired = high_vol_verifier.evaluate_verification_window(
        db=db_session,
        incident_id=ctx["inc"].id,
        organization_id=ctx["org"].id,
        window_start=start_at,
        window_end=deadline,
        evaluated_at=deadline + timedelta(seconds=1),
    )
    assert low_vol_expired.outcome == VerificationOutcome.UNVERIFIED_TIMEOUT

    # Default min_request_volume=3 passes after adding 1-req events up to >= 3 samples; test expired single-event finalize
    db_session.query(TelemetryEvent).delete()
    _add_healthy_samples(db_session, ctx, start_at=start_at, count=1, request_count=1)
    timed_out = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=deadline + timedelta(seconds=5),
        )
    )
    assert timed_out.outcome == VerificationOutcome.UNVERIFIED_TIMEOUT
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "FAILED"
    assert ctx["exec"].health_verification_status == "UNVERIFIED"
    assert ctx["inc"].status == "ESCALATED_MANUAL_INTERVENTION"


def test_forced_score_bypass_removed_across_queue_worker_executor_verifier():
    for fn in (
        PostRemediationVerifierService.evaluate_verification_window,
        PostRemediationVerifierService.verify_health,
        RemediationExecutorService.execute_remediation,
        RemediationExecutorService.evaluate_and_finalize_verification,
        process_remediation_execution_closed_loop,
        TaskQueueService.enqueue_remediation_execution_job,
    ):
        assert "force_health_score" not in inspect.signature(fn).parameters


@pytest.mark.parametrize("include_service", [True, False])
def test_query_starvation_avoided_with_over_500_unrelated_org_events(monkeypatch, db_session, include_service):
    ctx = _seed_verifying_context(db_session, include_service=include_service)
    _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    _transition_to_verifying(db_session, ctx, start_at=start_at)

    # Target-service recovery telemetry early in the window
    _add_healthy_samples(
        db_session,
        ctx,
        start_at=start_at,
        count=3,
        include_service_id=include_service,
    )

    # Flood >500 newer unrelated events in the same org inside the window
    unrelated_rows = [
        TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["source"].id,
            service_id=ctx["other_svc"].id if include_service else None,
            event_type="METRIC",
            metric_name="http_latency",
            latency_ms=2500.0,
            status_code=503,
            error_count=10,
            request_count=20,
            payload_json={"service_name": ctx["other_svc"].name},
            timestamp=start_at + timedelta(seconds=20, milliseconds=i),
            created_at=start_at + timedelta(seconds=20, milliseconds=i),
        )
        for i in range(600)
    ]
    db_session.add_all(unrelated_rows)
    db_session.commit()

    executor = RemediationExecutorService()
    decision = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=60),
        )
    )
    assert decision.outcome == VerificationOutcome.VERIFIED_PASS
    assert decision.sample_count == 3
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "SUCCESS"
    assert ctx["inc"].status == "RESOLVED"


def test_contradictory_evidence_stays_pending_then_unverified_at_deadline(monkeypatch, db_session):
    ctx = _seed_verifying_context(db_session)
    _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=10)
    _, deadline = _transition_to_verifying(db_session, ctx, start_at=start_at)

    samples = [
        TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["source"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=10.0,
            status_code=200,
            error_count=0,
            request_count=1,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=start_at + timedelta(seconds=i + 1),
            created_at=start_at + timedelta(seconds=i + 1),
        )
        for i in range(9)
    ]
    samples.append(
        TelemetryEvent(
            organization_id=ctx["org"].id,
            source_id=ctx["source"].id,
            service_id=ctx["svc"].id,
            event_type="METRIC",
            metric_name="latency",
            latency_ms=2000.0,
            status_code=500,
            error_count=1,
            request_count=1,
            payload_json={"service_name": ctx["svc"].name},
            timestamp=start_at + timedelta(seconds=15),
            created_at=start_at + timedelta(seconds=15),
        )
    )
    db_session.add_all(samples)
    db_session.commit()

    executor = RemediationExecutorService()
    before_deadline = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=30),
        )
    )
    assert before_deadline.outcome == VerificationOutcome.UNVERIFIED_PENDING
    assert before_deadline.healthy_count == 9
    assert before_deadline.degraded_count == 1
    assert before_deadline.health_score is None
    db_session.refresh(ctx["exec"])
    assert ctx["exec"].status == "VERIFYING"

    after_deadline = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=deadline + timedelta(seconds=1),
        )
    )
    assert after_deadline.outcome == VerificationOutcome.UNVERIFIED_TIMEOUT
    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "FAILED"
    assert ctx["exec"].health_verification_status == "UNVERIFIED"
    assert ctx["inc"].status == "ESCALATED_MANUAL_INTERVENTION"


def test_duplicate_and_concurrent_finalization_produce_single_audit_and_sse_sqlite_sim(
    monkeypatch, db_session
):
    """SQLite StaticPool concurrency & repeated-call idempotency simulation (not a substitute for PG FOR UPDATE)."""
    ctx = _seed_verifying_context(db_session)
    events = _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    _transition_to_verifying(db_session, ctx, start_at=start_at)
    _add_healthy_samples(db_session, ctx, start_at=start_at, count=3, latency_ms=30.0)

    SessionFactory = sessionmaker(bind=db_session.get_bind(), autocommit=False, autoflush=False)
    executor = RemediationExecutorService()

    async def _run_concurrent():
        s1 = SessionFactory()
        s2 = SessionFactory()
        try:
            return await asyncio.gather(
                executor.evaluate_and_finalize_verification(
                    db=s1,
                    execution_id=ctx["exec"].id,
                    organization_id=ctx["org"].id,
                    evaluated_at=start_at + timedelta(seconds=20),
                ),
                executor.evaluate_and_finalize_verification(
                    db=s2,
                    execution_id=ctx["exec"].id,
                    organization_id=ctx["org"].id,
                    evaluated_at=start_at + timedelta(seconds=21),
                ),
            )
        finally:
            s1.close()
            s2.close()

    r1, r2 = _run(_run_concurrent())
    assert r1.outcome == VerificationOutcome.VERIFIED_PASS
    assert r2.outcome == VerificationOutcome.VERIFIED_PASS

    dup = _run(
        executor.evaluate_and_finalize_verification(
            db=db_session,
            execution_id=ctx["exec"].id,
            organization_id=ctx["org"].id,
            evaluated_at=start_at + timedelta(seconds=25),
        )
    )
    assert dup.outcome == VerificationOutcome.VERIFIED_PASS

    audits = db_session.query(GovernanceAuditLog).filter(GovernanceAuditLog.incident_id == ctx["inc"].id).all()
    assert len(audits) == 1
    assert audits[0].event_type == "REMEDIATION_HEALTH_VERIFICATION_PASSED"
    assert AuditChainService.verify_organization_chain(db_session, ctx["org"].id).status == "VALID"
    assert len(events) == 2


def test_audit_failure_rolls_back_terminal_execution_and_incident_state(monkeypatch, db_session):
    ctx = _seed_verifying_context(db_session)
    events = _spy_sse(monkeypatch)
    start_at = ctx["t_base"] + timedelta(seconds=5)
    _transition_to_verifying(db_session, ctx, start_at=start_at)
    _add_healthy_samples(db_session, ctx, start_at=start_at, count=3, latency_ms=30.0)

    def _boom_audit(*_args, **_kwargs):
        raise RuntimeError("HMAC signing secret unavailable")

    monkeypatch.setattr(AuditChainService, "create_audit_entry", staticmethod(_boom_audit))

    executor = RemediationExecutorService()
    with pytest.raises(RuntimeError, match="HMAC signing secret unavailable"):
        _run(
            executor.evaluate_and_finalize_verification(
                db=db_session,
                execution_id=ctx["exec"].id,
                organization_id=ctx["org"].id,
                evaluated_at=start_at + timedelta(seconds=20),
            )
        )

    db_session.refresh(ctx["exec"])
    db_session.refresh(ctx["inc"])
    assert ctx["exec"].status == "VERIFYING"
    assert ctx["exec"].health_verification_status == "PENDING"
    assert ctx["inc"].status == "VERIFYING"
    assert events == []


def test_postgres_concurrent_finalization_row_locking(monkeypatch):
    """Real PostgreSQL SELECT ... FOR UPDATE multi-connection concurrency test (requires PG CI DATABASE_URL)."""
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

    from app.schemas.events import RootGuardEventType

    pg_engine = create_engine(pg_url, pool_size=5, max_overflow=5)
    PgSession = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    events = _spy_sse(monkeypatch)

    setup_db = PgSession()
    org_id = None
    inc_id = None
    gov_id = None
    exec_id = None
    try:
        try:
            ctx = _seed_verifying_context(setup_db)
            org_id = ctx["org"].id
            inc_id = ctx["inc"].id
            gov_id = ctx["gov"].id
            exec_id = ctx["exec"].id
            start_at = ctx["t_base"] + timedelta(seconds=5)
            _transition_to_verifying(setup_db, ctx, start_at=start_at)
            _add_healthy_samples(setup_db, ctx, start_at=start_at, count=3, latency_ms=30.0)
        finally:
            setup_db.close()

        barrier = threading.Barrier(2)
        results = []
        results_lock = threading.Lock()
        errors = []

        def _worker(eval_offset_sec: int):
            sess = PgSession()
            try:
                barrier.wait(timeout=10)
                res = asyncio.run(
                    RemediationExecutorService().evaluate_and_finalize_verification(
                        db=sess,
                        execution_id=exec_id,
                        organization_id=org_id,
                        evaluated_at=start_at + timedelta(seconds=eval_offset_sec),
                    )
                )
                with results_lock:
                    results.append(res)
            except Exception as exc:
                with results_lock:
                    errors.append(exc)
            finally:
                sess.close()

        t1 = threading.Thread(target=_worker, args=(20,))
        t2 = threading.Thread(target=_worker, args=(21,))
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)

        assert not t1.is_alive() and not t2.is_alive()
        assert errors == []
        assert len(results) == 2
        assert all(r.outcome == VerificationOutcome.VERIFIED_PASS for r in results)
        # Strictly one concurrent caller performed the transition; the other observed the committed row and skipped.
        assert sum("Post-remediation health recovery VERIFIED" in r.summary for r in results) == 1
        assert sum("skipped duplicate verification" in r.summary for r in results) == 1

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
            assert final_exec is not None and final_exec.status == "SUCCESS"
            assert final_exec.health_verification_status == "PASSED"
            assert final_inc is not None and final_inc.status == "RESOLVED"
            assert len(audits) == 1
            assert audits[0].event_type == "REMEDIATION_HEALTH_VERIFICATION_PASSED"
            assert AuditChainService.verify_organization_chain(verify_db, org_id).status == "VALID"
            assert len(events) == 2
            assert {ev[0] for ev in events} == {
                RootGuardEventType.REMEDIATION_HEALTH_VERIFICATION_PASSED,
                RootGuardEventType.INCIDENT_STATUS_CHANGED,
            }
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
