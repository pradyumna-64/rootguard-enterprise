"""Unit & Integration Tests for Incident Generator (Sprint 4.3.1)."""

import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy.orm import Session

from app.schemas.incident import (
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from app.schemas.telemetry import (
    BlastRadiusScope,
    BusinessFlowContext,
    BusinessRiskContext,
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
from app.services.incident_generator import IncidentGeneratorService
from app.services.service_health_engine import ServiceHealthEngineService


@pytest.fixture(autouse=True)
def reset_all_engine_states():
    ServiceHealthEngineService.clear_accumulators()
    BusinessRiskEngineService.clear_history()
    IncidentGeneratorService.clear_cache()
    yield
    ServiceHealthEngineService.clear_accumulators()
    BusinessRiskEngineService.clear_history()
    IncidentGeneratorService.clear_cache()


@pytest.fixture
def sample_pipeline_contexts():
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

    risk_ctx = BusinessRiskContext(
        evaluation_id=uuid.uuid4(),
        organization_id=org_id,
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        service_id=svc_id,
        service_name="Checkout Service",
        health_status="HEALTHY",
        health_score=100.0,
        impact_severity="NONE",
        blast_radius_score=0.0,
        business_risk_score=0.0,
        business_risk_level=BusinessRiskLevel.NONE,
        business_priority="P4",
        affected_business_capabilities=["Customer Checkout"],
        customer_impact_level="NONE",
        operational_impact_level="LOCALIZED",
        risk_contributors=[],
        recommended_escalation_level=RecommendedEscalationLevel.NONE,
        risk_trend=RiskTrend.STABLE,
        risk_delta_5m=0.0,
        evaluated_at=datetime.now(timezone.utc),
    )

    return flow_ctx, health_ctx, impact_ctx, risk_ctx


def test_no_incident_generated_for_healthy_service(db_session: Session, sample_pipeline_contexts):
    flow_ctx, health_ctx, impact_ctx, risk_ctx = sample_pipeline_contexts
    gen_svc = IncidentGeneratorService()

    created, reason, dedupe, incident_ctx = gen_svc.generate_incident(
        db_session, flow_ctx, health_ctx, impact_ctx, risk_ctx
    )

    assert created is False
    assert reason == "HEALTHY_NO_INCIDENT"
    assert incident_ctx is None


def test_critical_incident_generation_and_ownership(db_session: Session, sample_pipeline_contexts):
    flow_ctx, health_ctx, impact_ctx, risk_ctx = sample_pipeline_contexts

    health_ctx.health_status = ServiceHealthStatus.CRITICAL.value
    health_ctx.health_score = 0.0

    risk_ctx.business_risk_score = 100.0
    risk_ctx.business_risk_level = BusinessRiskLevel.CRITICAL
    risk_ctx.business_priority = "P1"

    gen_svc = IncidentGeneratorService()
    created, reason, dedupe, incident_ctx = gen_svc.generate_incident(
        db_session, flow_ctx, health_ctx, impact_ctx, risk_ctx
    )

    assert created is True
    assert reason == "RISK_THRESHOLD_EXCEEDED"
    assert dedupe == "CREATED_NEW_INCIDENT"
    assert incident_ctx is not None
    assert incident_ctx.incident_severity == IncidentSeverity.CRITICAL
    assert incident_ctx.incident_priority == IncidentPriority.P1
    assert incident_ctx.incident_status == IncidentStatus.OPEN
    assert incident_ctx.recommended_owner == "Checkout & Order Management Team"


def test_sliding_window_deduplication(db_session: Session, sample_pipeline_contexts):
    flow_ctx, health_ctx, impact_ctx, risk_ctx = sample_pipeline_contexts

    health_ctx.health_score = 10.0
    risk_ctx.business_risk_score = 90.0
    gen_svc = IncidentGeneratorService()

    # First invocation -> Creates Incident
    created1, _, dedupe1, ctx1 = gen_svc.generate_incident(db_session, flow_ctx, health_ctx, impact_ctx, risk_ctx)
    assert created1 is True
    assert dedupe1 == "CREATED_NEW_INCIDENT"

    # Second invocation within 15 minutes -> Deduplicated
    created2, _, dedupe2, ctx2 = gen_svc.generate_incident(db_session, flow_ctx, health_ctx, impact_ctx, risk_ctx)
    assert created2 is False
    assert dedupe2 == "SUPPRESSED_ACTIVE_INCIDENT_EXISTS"
    assert ctx2.incident_id == ctx1.incident_id


def test_incident_reopen_behavior(db_session: Session, sample_pipeline_contexts):
    flow_ctx, health_ctx, impact_ctx, risk_ctx = sample_pipeline_contexts

    health_ctx.health_score = 10.0
    risk_ctx.business_risk_score = 90.0
    gen_svc = IncidentGeneratorService()

    # Create & Resolve Incident
    _, _, _, ctx = gen_svc.generate_incident(db_session, flow_ctx, health_ctx, impact_ctx, risk_ctx)
    assert ctx is not None
    ctx.incident_status = IncidentStatus.RESOLVED

    # Telemetry degrades again within 15 mins -> Reopen Incident
    created_reopen, _, dedupe_reopen, ctx_reopen = gen_svc.generate_incident(
        db_session, flow_ctx, health_ctx, impact_ctx, risk_ctx
    )

    assert created_reopen is True
    assert dedupe_reopen == "REOPENED_EXISTING_INCIDENT"
    assert ctx_reopen.incident_status == IncidentStatus.INVESTIGATING
    assert ctx_reopen.incident_id == ctx.incident_id
