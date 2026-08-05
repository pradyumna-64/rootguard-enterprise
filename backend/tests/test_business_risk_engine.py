"""Unit & Integration Tests for Business Risk Engine (Sprint 4.2.4)."""

import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy.orm import Session

from app.schemas.telemetry import (
    BlastRadiusScope,
    BusinessFlowContext,
    BusinessRiskLevel,
    ImpactContext,
    ImpactSeverity,
    ImpactTrend,
    RecommendedEscalationLevel,
    RiskTrend,
    ServiceHealthContext,
    ServiceHealthStatus,
    SLABudgetStatus,
)
from app.services.business_risk_engine import BusinessRiskEngineService
from app.services.service_health_engine import ServiceHealthEngineService


@pytest.fixture(autouse=True)
def reset_engine_state():
    ServiceHealthEngineService.clear_accumulators()
    BusinessRiskEngineService.clear_history()
    yield
    ServiceHealthEngineService.clear_accumulators()
    BusinessRiskEngineService.clear_history()


@pytest.fixture
def sample_contexts():
    svc_id = uuid.uuid4()
    flow_id = uuid.uuid4()
    org_id = uuid.uuid4()
    env_id = uuid.uuid4()

    flow_ctx = BusinessFlowContext(
        event_id=uuid.uuid4(),
        organization_id=org_id,
        source_id=uuid.uuid4(),
        environment_id=env_id,
        environment_name="Development",
        environment_type="DEV",
        service_id=svc_id,
        service_name="Checkout Service",
        service_type="MICROSERVICE",
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        business_flow_version=1,
        flow_sla_max_latency_ms=1000.0,
        associated_flow_ids=[flow_id],
        associated_flow_names=["Order Flow"],
        node_id="node-checkout",
        node_name="Checkout Service",
        node_criticality="HIGH",
        is_entry_point=False,
        node_sla_latency_ms=200.0,
        upstream_node_ids=["node-customer"],
        downstream_node_ids=["node-payment"],
        mapping_status="FULLY_MAPPED",
        mapped_at=datetime.now(timezone.utc),
    )

    health_ctx = ServiceHealthContext(
        service_id=svc_id,
        service_name="Checkout Service",
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        health_status=ServiceHealthStatus.HEALTHY,
        health_score=100.0,
        raw_health_score=100.0,
        sla_status=SLABudgetStatus.COMPLIANT,
        latency_current_ms=100.0,
        latency_p95_ms=100.0,
        error_rate_pct=0.0,
        throughput_rpm=10.0,
        active_violations=[],
        node_criticality="HIGH",
        evaluated_at=datetime.now(timezone.utc),
    )

    impact_ctx = ImpactContext(
        evaluation_id=uuid.uuid4(),
        service_id=svc_id,
        service_name="Checkout Service",
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        health_status="HEALTHY",
        health_score=100.0,
        sla_status="COMPLIANT",
        impact_severity=ImpactSeverity.NONE,
        blast_radius_scope=BlastRadiusScope.LOCALIZED,
        blast_radius_score=0.0,
        entry_point_impacted=False,
        impacted_entry_point_nodes=[],
        impacted_downstream_service_ids=[],
        impacted_downstream_service_names=[],
        impacted_upstream_service_ids=[],
        affected_flow_ids=[flow_id],
        affected_flow_names=["Order Flow"],
        max_downstream_depth=0,
        propagation_factor=1.0,
        impact_trend=ImpactTrend.STABLE,
        cascade_velocity_rpm=0.0,
        analyzed_at=datetime.now(timezone.utc),
    )

    return flow_ctx, health_ctx, impact_ctx


def test_zero_business_risk_for_healthy_service(db_session: Session, sample_contexts):
    flow_ctx, health_ctx, impact_ctx = sample_contexts
    risk_svc = BusinessRiskEngineService()

    risk_ctx, breakdown = risk_svc.evaluate_business_risk(db_session, flow_ctx, health_ctx, impact_ctx)

    assert risk_ctx.business_risk_score == 0.0
    assert risk_ctx.business_risk_level == BusinessRiskLevel.NONE
    assert risk_ctx.business_priority == "P4"
    assert risk_ctx.recommended_escalation_level == RecommendedEscalationLevel.NONE
    assert len(risk_ctx.affected_business_capabilities) > 0


def test_critical_business_risk_and_escalation_overrides(db_session: Session, sample_contexts):
    flow_ctx, health_ctx, impact_ctx = sample_contexts
    
    health_ctx.health_status = ServiceHealthStatus.CRITICAL.value
    health_ctx.health_score = 10.0
    health_ctx.sla_status = SLABudgetStatus.VIOLATED.value

    impact_ctx.impact_severity = ImpactSeverity.CRITICAL
    impact_ctx.blast_radius_score = 90.0
    impact_ctx.entry_point_impacted = True
    impact_ctx.impacted_entry_point_nodes = ["node-checkout"]

    risk_svc = BusinessRiskEngineService()
    risk_ctx, breakdown = risk_svc.evaluate_business_risk(db_session, flow_ctx, health_ctx, impact_ctx)

    assert risk_ctx.business_risk_score == 100.0
    assert risk_ctx.business_risk_level == BusinessRiskLevel.CRITICAL
    assert risk_ctx.business_priority == "P1"
    assert risk_ctx.recommended_escalation_level == RecommendedEscalationLevel.EXECUTIVE
    assert len(risk_ctx.risk_contributors) > 0


def test_fallback_capability_mapping(db_session: Session, sample_contexts):
    flow_ctx, health_ctx, impact_ctx = sample_contexts
    flow_ctx.service_name = "Unknown Custom Engine"

    risk_svc = BusinessRiskEngineService()
    capabilities = risk_svc._resolve_business_capabilities(db_session, flow_ctx, impact_ctx)

    assert "Unknown Custom Engine Operations" in capabilities
