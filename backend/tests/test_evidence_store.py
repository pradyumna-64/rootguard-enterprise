"""Unit & Integration Tests for Evidence Store (Sprint 4.3.2)."""

import hashlib
import json
import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy.orm import Session

from app.schemas.incident import (
    CollectionStatus,
    IncidentContext,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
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
from app.services.evidence_store import EvidenceStoreService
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
def sample_evidence_pipeline_contexts():
    svc_id = uuid.uuid4()
    flow_id = uuid.uuid4()
    org_id = uuid.uuid4()
    env_id = uuid.uuid4()
    inc_id = uuid.uuid4()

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
        health_status=ServiceHealthStatus.CRITICAL,
        health_score=10.0,
        raw_health_score=10.0,
        sla_status=SLABudgetStatus.VIOLATED,
        latency_current_ms=500.0,
        latency_p95_ms=500.0,
        error_rate_pct=25.0,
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
        health_status="CRITICAL",
        health_score=10.0,
        sla_status="VIOLATED",
        impact_severity=ImpactSeverity.CRITICAL,
        blast_radius_scope=BlastRadiusScope.FLOW_LEVEL,
        blast_radius_score=80.0,
        entry_point_impacted=True,
        impacted_entry_point_nodes=["node-checkout"],
        impacted_downstream_service_ids=[],
        impacted_downstream_service_names=["Payment Service"],
        impacted_upstream_service_ids=[],
        affected_flow_ids=[flow_id],
        affected_flow_names=["Order Flow"],
        max_downstream_depth=1,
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
        health_status="CRITICAL",
        health_score=10.0,
        impact_severity="CRITICAL",
        blast_radius_score=80.0,
        business_risk_score=95.0,
        business_risk_level=BusinessRiskLevel.CRITICAL,
        business_priority="P1",
        affected_business_capabilities=["Customer Checkout", "Payment Authorization"],
        customer_impact_level="SEVERE",
        operational_impact_level="CRITICAL",
        risk_contributors=[],
        recommended_escalation_level=RecommendedEscalationLevel.EXECUTIVE,
        risk_trend=RiskTrend.STABLE,
        risk_delta_5m=0.0,
        evaluated_at=datetime.now(timezone.utc),
    )

    inc_ctx = IncidentContext(
        incident_id=inc_id,
        organization_id=org_id,
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        service_id=svc_id,
        service_name="Checkout Service",
        incident_title="[CRITICAL] Checkout Service Degradation",
        incident_description="Critical failure on Checkout Service",
        incident_type=IncidentType.ERROR_RATE,
        incident_status=IncidentStatus.OPEN,
        incident_severity=IncidentSeverity.CRITICAL,
        incident_priority=IncidentPriority.P1,
        incident_source="BUSINESS_RISK_ENGINE",
        business_risk_score=95.0,
        affected_business_capabilities=["Customer Checkout"],
        impacted_services=["Checkout Service", "Payment Service"],
        recommended_owner="Checkout & Order Management Team",
        generated_at=datetime.now(timezone.utc),
    )

    return flow_ctx, health_ctx, impact_ctx, risk_ctx, inc_ctx


def test_complete_evidence_collection_and_integrity_hash(db_session: Session, sample_evidence_pipeline_contexts):
    flow_ctx, health_ctx, impact_ctx, risk_ctx, inc_ctx = sample_evidence_pipeline_contexts
    ev_svc = EvidenceStoreService()

    ev_dto, status_val, duration_ms, hash_val, sizes, missing = ev_svc.collect_and_store_evidence(
        db_session, inc_ctx, flow_ctx, health_ctx, impact_ctx, risk_ctx
    )

    assert ev_dto is not None
    assert status_val == CollectionStatus.COMPLETE
    assert ev_dto.evidence_version == 1
    assert len(ev_dto.integrity_hash) == 64
    assert ev_dto.metrics_snapshot["latency_current_ms"] == 500.0
    assert ev_dto.topology_snapshot["business_flow_version"] == 1


def test_telemetry_event_capping_warning_status(db_session: Session, sample_evidence_pipeline_contexts):
    flow_ctx, health_ctx, impact_ctx, risk_ctx, inc_ctx = sample_evidence_pipeline_contexts
    ev_svc = EvidenceStoreService()

    # Pass 600 simulated events (> 500 cap)
    large_event_list = [{"event_id": str(uuid.uuid4())} for _ in range(600)]

    ev_dto, status_val, duration_ms, hash_val, sizes, missing = ev_svc.collect_and_store_evidence(
        db_session, inc_ctx, flow_ctx, health_ctx, impact_ctx, risk_ctx, raw_telemetry_events=large_event_list
    )

    assert status_val == CollectionStatus.COMPLETE_WITH_WARNINGS
    assert len(ev_dto.telemetry_events) == 500


def test_append_only_evidence_versioning(db_session: Session, sample_evidence_pipeline_contexts):
    flow_ctx, health_ctx, impact_ctx, risk_ctx, inc_ctx = sample_evidence_pipeline_contexts
    ev_svc = EvidenceStoreService()

    # Version 1
    ev_v1, _, _, _, _, _ = ev_svc.collect_and_store_evidence(
        db_session, inc_ctx, flow_ctx, health_ctx, impact_ctx, risk_ctx
    )
    assert ev_v1.evidence_version == 1

    # Version 2 for same incident_id
    ev_v2, _, _, _, _, _ = ev_svc.collect_and_store_evidence(
        db_session, inc_ctx, flow_ctx, health_ctx, impact_ctx, risk_ctx
    )
    assert ev_v2.evidence_version == 2
    assert ev_v2.parent_evidence_id == ev_v1.evidence_id


def test_evidence_retrieval_functions(db_session: Session, sample_evidence_pipeline_contexts):
    flow_ctx, health_ctx, impact_ctx, risk_ctx, inc_ctx = sample_evidence_pipeline_contexts
    ev_svc = EvidenceStoreService()

    ev_v1, _, _, _, _, _ = ev_svc.collect_and_store_evidence(
        db_session, inc_ctx, flow_ctx, health_ctx, impact_ctx, risk_ctx
    )

    retrieved = ev_svc.get_evidence_by_incident_id(db_session, inc_ctx.incident_id)
    assert retrieved is not None
    assert retrieved.evidence_id == ev_v1.evidence_id

    service_list = ev_svc.list_evidence_by_service_id(db_session, flow_ctx.service_id)
    assert len(service_list) > 0
    assert service_list[0].service_id == flow_ctx.service_id
