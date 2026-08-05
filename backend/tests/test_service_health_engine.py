"""Unit & Integration Tests for Service Health Engine (Sprint 4.2.2)."""

import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy.orm import Session

from app.schemas.telemetry import (
    BusinessFlowContext,
    ScoreTrend,
    ServiceHealthStatus,
    SLABudgetStatus,
)
from app.services.service_health_engine import ServiceHealthEngineService, SlidingWindowAccumulator


@pytest.fixture(autouse=True)
def reset_accumulators():
    """Clear in-memory accumulators before each test."""
    ServiceHealthEngineService.clear_accumulators()
    yield
    ServiceHealthEngineService.clear_accumulators()


@pytest.fixture
def sample_business_flow_context() -> BusinessFlowContext:
    return BusinessFlowContext(
        event_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        environment_id=uuid.uuid4(),
        environment_name="Development",
        environment_type="DEV",
        service_id=uuid.uuid4(),
        service_name="Order Service",
        service_type="MICROSERVICE",
        business_flow_id=uuid.uuid4(),
        business_flow_name="Order Processing Flow",
        business_flow_version=1,
        flow_sla_max_latency_ms=1000.0,
        associated_flow_ids=[],
        associated_flow_names=[],
        node_id="node-order",
        node_name="Order Service",
        node_criticality="HIGH",
        is_entry_point=True,
        node_sla_latency_ms=200.0,
        upstream_node_ids=[],
        downstream_node_ids=["node-payment"],
        mapping_status="FULLY_MAPPED",
        mapped_at=datetime.now(timezone.utc),
    )


def test_sliding_window_accumulator_and_p95():
    acc = SlidingWindowAccumulator(window_seconds=60)
    now = datetime.now(timezone.utc).timestamp()

    # Add 10 samples: latencies 10, 20, ..., 100
    for i in range(1, 11):
        acc.add_sample(timestamp_epoch=now, latency_ms=float(i * 10), is_error=(i == 10))

    p95, error_rate, throughput, total = acc.get_metrics(now)
    assert total == 10
    assert p95 == 100.0  # P95 of 10 samples is max
    assert error_rate == 10.0  # 1 error out of 10 = 10%
    assert throughput == 10.0  # 10 samples / 60s * 60 = 10 RPM


def test_healthy_service_evaluation(db_session: Session, sample_business_flow_context: BusinessFlowContext):
    service = ServiceHealthEngineService(db_session)
    now = datetime.now(timezone.utc)

    # Ingest clean telemetry within SLA (100ms vs 200ms target)
    health_ctx = service.evaluate_service_health(
        flow_context=sample_business_flow_context,
        latency_ms=100.0,
        status_code=200,
        is_error=False,
        event_timestamp=now,
    )

    assert health_ctx.health_status == ServiceHealthStatus.HEALTHY
    assert health_ctx.health_score == 100.0
    assert health_ctx.sla_status == SLABudgetStatus.COMPLIANT
    assert health_ctx.error_rate_pct == 0.0
    assert len(health_ctx.active_violations) == 0


def test_degraded_service_evaluation(db_session: Session, sample_business_flow_context: BusinessFlowContext):
    service = ServiceHealthEngineService(db_session)
    now = datetime.now(timezone.utc)

    # Ingest telemetry breaching SLA warning threshold (260ms vs 200ms target)
    health_ctx = service.evaluate_service_health(
        flow_context=sample_business_flow_context,
        latency_ms=260.0,
        status_code=200,
        is_error=False,
        event_timestamp=now,
    )

    assert health_ctx.health_status == ServiceHealthStatus.DEGRADED
    assert health_ctx.sla_status == SLABudgetStatus.WARNING
    assert health_ctx.health_score < 100.0
    assert "LATENCY_SLA_WARNING" in health_ctx.active_violations


def test_critical_service_evaluation(db_session: Session, sample_business_flow_context: BusinessFlowContext):
    service = ServiceHealthEngineService(db_session)
    now = datetime.now(timezone.utc)

    # Ingest severe errors (HTTP 500) and major latency breach (500ms vs 200ms target)
    for _ in range(5):
        health_ctx = service.evaluate_service_health(
            flow_context=sample_business_flow_context,
            latency_ms=500.0,
            status_code=500,
            is_error=True,
            event_timestamp=now,
        )

    assert health_ctx.health_status == ServiceHealthStatus.CRITICAL
    assert health_ctx.sla_status == SLABudgetStatus.VIOLATED
    assert health_ctx.health_score < 50.0
    assert "HIGH_ERROR_RATE" in health_ctx.active_violations or "LATENCY_SLA_VIOLATED" in health_ctx.active_violations


def test_ema_smoothing_and_trend(db_session: Session, sample_business_flow_context: BusinessFlowContext):
    service = ServiceHealthEngineService(db_session)
    now = datetime.now(timezone.utc)

    # Initial good score
    ctx1 = service.evaluate_service_health(
        flow_context=sample_business_flow_context, latency_ms=100.0, status_code=200, is_error=False, event_timestamp=now
    )
    assert ctx1.health_score == 100.0

    # Sudden error sample - raw score drops, but EMA smooths the transition
    ctx2 = service.evaluate_service_health(
        flow_context=sample_business_flow_context, latency_ms=400.0, status_code=500, is_error=True, event_timestamp=now
    )
    assert ctx2.raw_health_score < ctx2.health_score  # Raw score is lower than smoothed score due to EMA smoothing
