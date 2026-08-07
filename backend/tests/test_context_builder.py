"""Unit and integration tests for AI Decision Engine Context Builder (Sprint 5.1)."""

import uuid
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.schemas.ai import (
    CompletenessStatus,
    ContextValidationStatus,
    DecisionContext,
)
from app.schemas.incident import (
    CollectionStatus,
    EvidenceSummary,
    IncidentContext,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    SummaryQuality,
    SummaryStatus,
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
    RiskContributor,
    SLABudgetStatus,
    ServiceHealthContext,
    ServiceHealthStatus,
)
from app.services.context_builder import ContextBuilderService


@pytest.fixture
def mock_domain_contexts():
    svc_id = uuid.uuid4()
    flow_id = uuid.uuid4()
    org_id = uuid.uuid4()
    env_id = uuid.uuid4()
    inc_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    sum_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    flow_ctx = BusinessFlowContext(
        event_id=uuid.uuid4(),
        organization_id=org_id,
        source_id=uuid.uuid4(),
        environment_id=env_id,
        environment_name="Production",
        environment_type="PROD",
        service_id=svc_id,
        service_name="Payment Gateway",
        service_type="MICROSERVICE",
        business_flow_id=flow_id,
        business_flow_name="Checkout Flow",
        business_flow_version=1,
        flow_sla_max_latency_ms=1000.0,
        associated_flow_ids=[flow_id],
        associated_flow_names=["Checkout Flow"],
        node_id="node-payment",
        node_name="Payment Gateway",
        node_criticality="CRITICAL",
        is_entry_point=True,
        node_sla_latency_ms=300.0,
        upstream_node_ids=["node-cart"],
        downstream_node_ids=["node-bank-auth"],
        mapping_status="MAPPED",
        mapped_at=now,
    )

    health_ctx = ServiceHealthContext(
        service_id=svc_id,
        service_name="Payment Gateway",
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Checkout Flow",
        health_status=ServiceHealthStatus.CRITICAL,
        health_score=25.0,
        raw_health_score=20.0,
        sla_status=SLABudgetStatus.VIOLATED,
        latency_current_ms=850.0,
        latency_p95_ms=1200.0,
        error_rate_pct=15.5,
        throughput_rpm=450.0,
        active_violations=["LATENCY_SLA_EXCEEDED", "ERROR_RATE_HIGH"],
        node_criticality="HIGH",
        evaluated_at=now,
    )

    impact_ctx = ImpactContext(
        evaluation_id=uuid.uuid4(),
        service_id=svc_id,
        service_name="Payment Gateway",
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Checkout Flow",
        health_status="CRITICAL",
        health_score=25.0,
        sla_status="VIOLATED",
        impact_severity=ImpactSeverity.CRITICAL,
        blast_radius_scope=BlastRadiusScope.SYSTEM_WIDE,
        blast_radius_score=85.0,
        entry_point_impacted=True,
        impacted_downstream_service_names=["Order Service", "Notification Service"],
        affected_flow_names=["Checkout Flow", "Subscription Flow"],
        max_downstream_depth=3,
        propagation_factor=1.8,
        impact_trend=ImpactTrend.EXPANDING,
        cascade_velocity_rpm=12.5,
        analyzed_at=now,
    )

    risk_ctx = BusinessRiskContext(
        evaluation_id=uuid.uuid4(),
        organization_id=org_id,
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Checkout Flow",
        service_id=svc_id,
        service_name="Payment Gateway",
        health_status="CRITICAL",
        health_score=25.0,
        impact_severity="CRITICAL",
        blast_radius_score=85.0,
        business_risk_score=92.0,
        business_risk_level=BusinessRiskLevel.CRITICAL,
        business_priority="P1",
        affected_business_capabilities=["Online Payment Processing", "Revenue Collection"],
        customer_impact_level="SEVERE",
        operational_impact_level="CRITICAL",
        risk_contributors=[
            RiskContributor(
                factor="BLAST_RADIUS",
                weight=0.4,
                contribution_score=34.0,
                description="High blast radius across 2 flows",
            )
        ],
        recommended_escalation_level=RecommendedEscalationLevel.EXECUTIVE,
        evaluated_at=now,
    )

    inc_ctx = IncidentContext(
        incident_id=inc_id,
        organization_id=org_id,
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Checkout Flow",
        service_id=svc_id,
        service_name="Payment Gateway",
        incident_title="High Latency and Error Rate in Payment Gateway",
        incident_description="Critical degradation affecting online checkout",
        incident_type=IncidentType.SYSTEM_DEGRADATION,
        incident_status=IncidentStatus.OPEN,
        incident_severity=IncidentSeverity.CRITICAL,
        incident_priority=IncidentPriority.P1,
        recommended_owner="Payments Squad",
        business_risk_score=92.0,
        affected_business_capabilities=["Online Payment Processing"],
        impacted_services=["Payment Gateway", "Order Service"],
        generated_at=now,
    )

    ev_sum = EvidenceSummary(
        summary_id=sum_id,
        incident_id=inc_id,
        evidence_id=ev_id,
        summary_version=1,
        template_version="1.0",
        executive_summary="Payment Gateway latency spike causing checkout failures.",
        technical_summary="P95 latency reached 1200ms with 15.5% 5xx error rate.",
        timeline_summary=[{"timestamp": str(now), "event": "Error rate spiked above threshold"}],
        primary_service="Payment Gateway",
        affected_services=["Payment Gateway", "Order Service"],
        affected_business_capabilities=["Online Payment Processing"],
        logs_summary=[{"level": "ERROR", "message": "Connection pool exhausted"}],
        traces_summary=[{"span_id": "span-123", "duration_ms": 1200.0}],
        severity_summary="CRITICAL",
        escalation_summary="EXECUTIVE",
        integrity_verified=True,
        evidence_integrity_hash="a1b2c3d4e5f67890a1b2c3d4e5f67890a1b2c3d4e5f67890a1b2c3d4e5f67890",
        hash_verified_at=now,
        verified_version=1,
        summary_status=SummaryStatus.GENERATED,
        summary_quality=SummaryQuality.COMPLETE,
        generated_at=now,
    )

    return {
        "flow_ctx": flow_ctx,
        "health_ctx": health_ctx,
        "impact_ctx": impact_ctx,
        "risk_ctx": risk_ctx,
        "inc_ctx": inc_ctx,
        "ev_sum": ev_sum,
    }


def test_full_context_fusion_optimal(mock_domain_contexts):
    """Test full 6-DTO context fusion producing OPTIMAL 100.0 completeness."""
    builder = ContextBuilderService()
    ctx = builder.assemble_context(
        incident_ctx=mock_domain_contexts["inc_ctx"],
        evidence_sum=mock_domain_contexts["ev_sum"],
        risk_ctx=mock_domain_contexts["risk_ctx"],
        impact_ctx=mock_domain_contexts["impact_ctx"],
        health_ctx=mock_domain_contexts["health_ctx"],
        flow_ctx=mock_domain_contexts["flow_ctx"],
    )

    assert isinstance(ctx, DecisionContext)
    assert ctx.metadata.completeness_score == 100.0
    assert ctx.metadata.completeness_status == CompletenessStatus.OPTIMAL
    assert ctx.metadata.validation_status == ContextValidationStatus.VALIDATED
    assert ctx.metadata.ready_for_ai is True
    assert len(ctx.metadata.context_hash) == 64
    assert ctx.metadata.context_version == "1.0.0"
    assert ctx.metadata.pipeline_version == "5.1.0"
    assert ctx.metadata.assembly_duration_ms >= 0.0

    assert ctx.quality_assessment.missing_contexts == []
    assert ctx.quality_assessment.missing_sections == []
    assert ctx.quality_assessment.validation_errors == []
    assert ctx.service_topology.business_flow_name == "Checkout Flow"
    assert ctx.incident_overview.incident_title == "High Latency and Error Rate in Payment Gateway"


def test_missing_optional_flow_context_high(mock_domain_contexts):
    """Test missing BusinessFlowContext producing HIGH status and fallback placeholders."""
    builder = ContextBuilderService()
    ctx = builder.assemble_context(
        incident_ctx=mock_domain_contexts["inc_ctx"],
        evidence_sum=mock_domain_contexts["ev_sum"],
        risk_ctx=mock_domain_contexts["risk_ctx"],
        impact_ctx=mock_domain_contexts["impact_ctx"],
        health_ctx=mock_domain_contexts["health_ctx"],
        flow_ctx=None,
    )

    assert ctx.metadata.completeness_score == 90.0
    assert ctx.metadata.completeness_status == CompletenessStatus.HIGH
    assert ctx.metadata.validation_status == ContextValidationStatus.VALIDATED_WITH_WARNINGS
    assert ctx.metadata.ready_for_ai is True
    assert "BusinessFlowContext" in ctx.quality_assessment.missing_contexts
    assert "service_topology" in ctx.quality_assessment.missing_sections
    assert ctx.service_topology.business_flow_name == "UNMAPPED_STANDALONE_SERVICE"
    assert ctx.service_topology.node_criticality == "UNKNOWN"


def test_missing_core_incident_context_critical(mock_domain_contexts):
    """Test missing IncidentContext resulting in ready_for_ai=False and CRITICAL_MISSING status."""
    builder = ContextBuilderService()
    ctx = builder.assemble_context(
        incident_ctx=None,
        evidence_sum=mock_domain_contexts["ev_sum"],
        risk_ctx=mock_domain_contexts["risk_ctx"],
        impact_ctx=mock_domain_contexts["impact_ctx"],
        health_ctx=mock_domain_contexts["health_ctx"],
        flow_ctx=mock_domain_contexts["flow_ctx"],
    )

    assert ctx.metadata.completeness_score == 75.0
    assert ctx.metadata.ready_for_ai is False
    assert "IncidentContext" in ctx.quality_assessment.missing_contexts
    assert "incident_overview" in ctx.quality_assessment.missing_sections
    assert ctx.incident_overview.incident_title == "UNSTRUCTURED_INCIDENT"


def test_identity_mismatch_validation_errors(mock_domain_contexts):
    """Test identity mismatch detection across contexts producing validation_errors."""
    inc_ctx = mock_domain_contexts["inc_ctx"]
    # Mutate service_id in health_ctx to trigger mismatch
    health_ctx = mock_domain_contexts["health_ctx"].model_copy(
        update={"service_id": uuid.uuid4()}
    )

    builder = ContextBuilderService()
    ctx = builder.assemble_context(
        incident_ctx=inc_ctx,
        evidence_sum=mock_domain_contexts["ev_sum"],
        risk_ctx=mock_domain_contexts["risk_ctx"],
        impact_ctx=mock_domain_contexts["impact_ctx"],
        health_ctx=health_ctx,
        flow_ctx=mock_domain_contexts["flow_ctx"],
    )

    assert ctx.metadata.validation_status == ContextValidationStatus.MISMATCH_DETECTED
    assert len(ctx.quality_assessment.validation_errors) > 0
    assert "Service ID mismatch" in ctx.quality_assessment.validation_errors[0]


def test_immutability_enforcement(mock_domain_contexts):
    """Test Pydantic ConfigDict(frozen=True) immutability guarantees."""
    builder = ContextBuilderService()
    ctx = builder.assemble_context(
        incident_ctx=mock_domain_contexts["inc_ctx"],
        evidence_sum=mock_domain_contexts["ev_sum"],
        risk_ctx=mock_domain_contexts["risk_ctx"],
        impact_ctx=mock_domain_contexts["impact_ctx"],
        health_ctx=mock_domain_contexts["health_ctx"],
        flow_ctx=mock_domain_contexts["flow_ctx"],
    )

    with pytest.raises(ValidationError):
        ctx.metadata.completeness_score = 50.0

    with pytest.raises(ValidationError):
        ctx.service_topology.business_flow_name = "Mutated Flow Name"


def test_execution_performance_under_15ms(mock_domain_contexts):
    """Verify context fusion algorithm executes in < 15ms target performance bound."""
    builder = ContextBuilderService()
    ctx = builder.assemble_context(
        incident_ctx=mock_domain_contexts["inc_ctx"],
        evidence_sum=mock_domain_contexts["ev_sum"],
        risk_ctx=mock_domain_contexts["risk_ctx"],
        impact_ctx=mock_domain_contexts["impact_ctx"],
        health_ctx=mock_domain_contexts["health_ctx"],
        flow_ctx=mock_domain_contexts["flow_ctx"],
    )

    assert ctx.metadata.assembly_duration_ms < 15.0


def test_verify_api_endpoint_integration(client: TestClient):
    """Test API endpoint POST /api/v1/ai/context/verify runtime verification."""
    # 1. Register & Login User
    client.post(
        "/api/v1/auth/register",
        json={"email": "ai_context_user@rootguard.enterprise", "password": "Password123!", "full_name": "AI Lead"},
    )

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "ai_context_user@rootguard.enterprise", "password": "Password123!"},
    )
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Create Workspace / Organization
    org_res = client.post("/api/v1/organizations", json={"name": "AI Context Test Org"}, headers=headers)
    org_id = org_res.json()["id"]

    # 3. Create Project & Service
    proj_res = client.post("/api/v1/projects", json={"organization_id": org_id, "name": "AI Test App"}, headers=headers)
    proj_id = proj_res.json()["id"]

    envs_res = client.get(f"/api/v1/environments?project_id={proj_id}", headers=headers)
    env_id = envs_res.json()[0]["id"]

    svc_res = client.post(
        "/api/v1/services",
        json={
            "environment_id": env_id,
            "name": "Order Service",
            "service_type": "MICROSERVICE",
            "criticality": "HIGH",
            "endpoint_url": "http://order-service:8080",
        },
        headers=headers,
    )
    svc_id = svc_res.json()["id"]

    client.post(
        "/api/v1/business-flows",
        json={"environment_id": env_id, "name": "Order Processing Flow", "template_type": "SHOPFLOW"},
        headers=headers,
    )

    payload = {
        "service_id": svc_id,
        "latency_ms": 550.0,
        "status_code": 500,
        "is_error": True,
        "include_business_flow": True,
        "reset_window": True,
    }

    res = client.post("/api/v1/ai/context/verify", json=payload, headers=headers)
    assert res.status_code == 200, res.text

    data = res.json()
    assert data["success"] is True
    assert data["context_created"] is True
    assert len(data["context_hash"]) == 64
    assert data["context_size_bytes"] > 0
    assert data["completeness_score"] >= 85.0
    assert data["ready_for_ai"] is True
    assert data["assembly_time_ms"] >= 0.0
    assert "decision_context" in data
    assert data["decision_context"]["metadata"]["context_version"] == "1.0.0"
