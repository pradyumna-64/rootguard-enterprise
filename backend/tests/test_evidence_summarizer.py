"""Unit tests for Evidence Summarizer Service and API Endpoint (Sprint 4.3.3)."""

import uuid
from datetime import datetime, timezone
import pytest

from app.models.evidence import IncidentEvidence, IncidentSummary
from app.schemas.incident import (
    CollectionStatus,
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
    ImpactSeverity,
    ImpactTrend,
    SLABudgetStatus,
    ServiceHealthContext,
    ServiceHealthStatus,
)
from app.services.business_risk_engine import BusinessRiskContext
from app.services.evidence_store import EvidenceStoreService
from app.services.evidence_summarizer import EvidenceSummarizerService, IntegrityVerificationError
from app.services.impact_analyzer import ImpactContext


@pytest.fixture
def sample_evidence(db_session):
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
        health_status=ServiceHealthStatus.CRITICAL,
        health_score=10.0,
        raw_health_score=10.0,
        sla_status=SLABudgetStatus.VIOLATED,
        latency_current_ms=500.0,
        latency_p95_ms=500.0,
        error_rate_pct=25.0,
        throughput_rpm=10.0,
        active_violations=["LATENCY_SLA_VIOLATED"],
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
        service_id=svc_id,
        service_name="Checkout Service",
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        health_status="CRITICAL",
        health_score=10.0,
        impact_severity="CRITICAL",
        blast_radius_score=80.0,
        business_risk_score=95.0,
        business_risk_level="CRITICAL",
        business_priority="P1",
        customer_impact_level="SEVERE",
        operational_impact_level="CRITICAL",
        recommended_escalation_level="EXECUTIVE",
        risk_contributors=[],
        affected_business_capabilities=["Payment Authorization", "Order Processing"],
        risk_trend="STABLE",
        risk_delta_5m=0.0,
        evaluated_at=datetime.now(timezone.utc),
    )

    inc_ctx = IncidentContext(
        incident_id=uuid.uuid4(),
        organization_id=org_id,
        environment_id=env_id,
        business_flow_id=flow_id,
        business_flow_name="Order Flow",
        service_id=svc_id,
        service_name="Checkout Service",
        incident_title="[CRITICAL] Order Flow failure",
        incident_description="Service failure",
        incident_type=IncidentType.SYSTEM_DEGRADATION,
        incident_status=IncidentStatus.OPEN,
        incident_severity=IncidentSeverity.CRITICAL,
        incident_priority=IncidentPriority.P1,
        incident_source="TEST",
        business_risk_score=95.0,
        affected_business_capabilities=["Payment Authorization"],
        impacted_services=["Checkout Service"],
        recommended_owner="Checkout Team",
        generated_at=datetime.now(timezone.utc),
    )

    store_svc = EvidenceStoreService()
    ev_dto, _, _, _, _, _ = store_svc.collect_and_store_evidence(
        db=db_session,
        incident_context=inc_ctx,
        flow_context=flow_ctx,
        health_context=health_ctx,
        impact_context=impact_ctx,
        risk_context=risk_ctx,
    )

    ev_model = db_session.query(IncidentEvidence).filter_by(evidence_id=ev_dto.evidence_id).first()
    return ev_model


def test_deterministic_summary_generation_and_integrity_verification(sample_evidence, db_session):
    """Verifies deterministic summary generation and SHA-256 integrity verification."""
    summarizer_svc = EvidenceSummarizerService(db_session=db_session)
    summary_dto, gen_time_ms, size_bytes, steps = summarizer_svc.summarize_evidence(sample_evidence)

    assert summary_dto.summary_id is not None
    assert summary_dto.incident_id == sample_evidence.incident_id
    assert summary_dto.evidence_id == sample_evidence.evidence_id
    assert summary_dto.summary_version == 1
    assert summary_dto.template_version == "1.0"

    assert "[CRITICAL] Incident on primary service 'Checkout Service'" in summary_dto.executive_summary
    assert "Service 'Checkout Service' experienced CRITICAL state" in summary_dto.technical_summary

    assert len(summary_dto.timeline_summary) == 7
    assert summary_dto.timeline_summary[0]["name"] == "Telemetry Event Capture"
    assert summary_dto.timeline_summary[6]["name"] == "Evidence Store & Verification"

    assert summary_dto.primary_service == "Checkout Service"
    assert summary_dto.severity_summary == "CRITICAL"
    assert summary_dto.escalation_summary == "EXECUTIVE"

    assert summary_dto.integrity_verified is True
    assert summary_dto.summary_status == SummaryStatus.GENERATED
    assert summary_dto.summary_quality == SummaryQuality.COMPLETE
    assert len(steps) == 8
    assert size_bytes > 0

    # Verify persisted in database
    persisted = db_session.query(IncidentSummary).filter_by(summary_id=summary_dto.summary_id).first()
    assert persisted is not None
    assert persisted.primary_service == "Checkout Service"


def test_sha256_integrity_hash_mismatch_failure(sample_evidence, db_session):
    """Verifies that an invalid SHA-256 checksum raises IntegrityVerificationError."""
    sample_evidence.integrity_hash = "0000000000000000000000000000000000000000000000000000000000000000"

    summarizer_svc = EvidenceSummarizerService(db_session=db_session)
    with pytest.raises(IntegrityVerificationError):
        summarizer_svc.summarize_evidence(sample_evidence)


def test_explicit_placeholder_generation_for_missing_sources(sample_evidence, db_session):
    """Verifies that missing evidence sources render explicit structured placeholders."""
    sample_evidence.log_metadata = []
    sample_evidence.trace_metadata = []
    sample_evidence.metrics_snapshot = {}
    sample_evidence.topology_snapshot = {}

    # Update integrity hash to reflect modified content
    sample_evidence.integrity_hash = EvidenceSummarizerService.compute_evidence_hash(sample_evidence)

    summarizer_svc = EvidenceSummarizerService(db_session=db_session)
    summary_dto, _, _, _ = summarizer_svc.summarize_evidence(sample_evidence)

    assert summary_dto.metrics_summary.get("status") == "UNAVAILABLE"
    assert "[METRICS_UNAVAILABLE:" in summary_dto.metrics_summary.get("placeholder", "")

    assert len(summary_dto.logs_summary) == 1
    assert "[LOGS_UNAVAILABLE:" in summary_dto.logs_summary[0]["message"]

    assert len(summary_dto.traces_summary) == 1
    assert "[TRACES_UNAVAILABLE:" in summary_dto.traces_summary[0]["operation_name"]

    assert summary_dto.summary_quality == SummaryQuality.DEGRADED


def test_summary_verification_endpoint(client, db_session):
    """Tests the POST /api/v1/incidents/summary/verify endpoint."""
    from app.api.deps import get_current_user
    from app.main import app
    from app.models.identity import Organization, OrganizationMember, Role, User
    from app.models.project_management import Environment, Project, Service

    role = db_session.query(Role).first()
    if not role:
        role = Role(name="Admin", code="ADMIN")
        db_session.add(role)

    org = db_session.query(Organization).first()
    if not org:
        org = Organization(name="Test Org", slug="test-org")
        db_session.add(org)
    db_session.commit()

    user = User(id=uuid.uuid4(), email="testuser@example.com", is_active=True, full_name="Test User", hashed_password="pw")
    db_session.add(user)
    db_session.commit()

    mem = OrganizationMember(id=uuid.uuid4(), organization_id=org.id, user_id=user.id, role_id=role.id)
    db_session.add(mem)
    db_session.commit()

    user_db = db_session.query(User).filter_by(id=user.id).first()
    app.dependency_overrides[get_current_user] = lambda: user_db

    from app.models.project_management import BusinessFlow, Environment, Project, Service

    proj = db_session.query(Project).first()
    if not proj:
        proj = Project(name="Test Project", organization_id=org.id)
        db_session.add(proj)
        db_session.commit()

    env = db_session.query(Environment).first()
    if not env:
        env = Environment(name="Development", environment_type="DEV", project_id=proj.id)
        db_session.add(env)
        db_session.commit()

    svc = db_session.query(Service).first()
    if not svc:
        svc = Service(
            name="Test Service",
            service_type="MICROSERVICE",
            environment_id=env.id,
        )
        db_session.add(svc)
        db_session.commit()

    graph_layout = {
        "nodes": [
            {
                "id": "node-1",
                "name": svc.name,
                "service_id": str(svc.id),
                "criticality": "HIGH",
            }
        ],
        "edges": [],
    }

    flow = db_session.query(BusinessFlow).first()
    if not flow:
        flow = BusinessFlow(
            id=uuid.uuid4(),
            environment_id=env.id,
            name="Test Business Flow",
            version=1,
            sla_max_latency_ms=500.0,
            is_active=True,
            graph_layout_json=graph_layout,
        )
        db_session.add(flow)
        db_session.commit()

    resp = client.post(
        "/api/v1/incidents/summary/verify",
        json={
            "service_id": str(svc.id),
            "latency_ms": 600.0,
            "status_code": 500,
            "is_error": True,
            "reset_window": True,
        },
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["summary_created"] is True
    assert data["integrity_verified"] is True
    assert data["section_count"] == 11
    assert len(data["generation_steps"]) == 8
    assert data["summary"] is not None
    assert data["summary"]["primary_service"] == svc.name

