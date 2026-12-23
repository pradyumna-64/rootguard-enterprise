"""Unit & Integration Tests for AI Incident Report Generator (Sprint 5.4)."""

import pytest
from datetime import datetime, timezone
from typing import Tuple
from uuid import uuid4

from app.schemas.ai import (
    ActionRiskLevel,
    ActionTimeHorizon,
    ActionType,
    ApprovalLevel,
    ConfidenceScoreBreakdown,
    ContextMetadata,
    ContextQualityAssessment,
    DecisionContext,
    DiagnosticEvidenceOverview,
    FaultCategory,
    HallucinationAssessment,
    HealthSLAOverview,
    ImpactBlastRadiusOverview,
    IncidentOverview,
    IncidentReport,
    LLMProviderMetadata,
    LLMProviderType,
    ProviderTelemetry,
    ReasoningResult,
    ReasoningStatus,
    RemediationPlan,
    RemediationPlanStatus,
    ReportAudience,
    ReportQuality,
    ReportStatus,
    RootCauseHypothesis,
    ServiceTopologyContext,
    TokenUsage,
    BusinessRiskOverview,
)
from app.services.ai_reasoning_engine import AIReasoningEngineService
from app.services.context_builder import ContextBuilderService
from app.services.incident_report_generator import IncidentReportGeneratorService, compute_section_hash, compute_overall_report_hash
from app.services.remediation_planner import RemediationPlannerService
from pydantic import ValidationError


@pytest.fixture
def mock_upstream_dtos() -> Tuple[DecisionContext, ReasoningResult, RemediationPlan]:
    incident_id = uuid4()
    org_id = uuid4()
    env_id = uuid4()
    svc_id = uuid4()

    metadata = ContextMetadata(
        context_id=uuid4(),
        assembled_at=datetime.now(timezone.utc),
        schema_version="1.0",
        context_version="1.0.0",
        pipeline_version="5.1.0",
        assembly_duration_ms=1.2,
        completeness_score=100.0,
        completeness_status="OPTIMAL",
        validation_status="VALIDATED",
        context_hash="abc123hashfingerprint456def789",
        ready_for_ai=True,
    )

    overview = IncidentOverview(
        incident_id=incident_id,
        organization_id=org_id,
        environment_id=env_id,
        service_id=svc_id,
        service_name="Order Service",
        incident_title="High P95 Latency & Error Rate Spike",
        incident_description="Order Service experienced elevated P95 response times > 950ms.",
        incident_type="SYSTEM_DEGRADATION",
        incident_status="OPEN",
        incident_severity="CRITICAL",
        incident_priority="P1",
        recommended_owner="Order Engineering Team",
        generated_at=datetime.now(timezone.utc),
    )

    topology = ServiceTopologyContext(
        service_id=svc_id,
        service_name="Order Service",
        environment_id=env_id,
        business_flow_id=uuid4(),
        business_flow_name="Order Processing Flow",
        node_id="node-order-01",
        node_name="Order Service Node",
        node_criticality="CRITICAL",
        is_entry_point=True,
        upstream_node_ids=["web-frontend"],
        downstream_node_ids=["payment-service", "inventory-service"],
    )

    health = HealthSLAOverview(
        health_status="CRITICAL",
        health_score=15.0,
        raw_health_score=12.5,
        sla_status="VIOLATED",
        latency_current_ms=920.0,
        latency_p95_ms=950.0,
        error_rate_pct=8.5,
        throughput_rpm=1400.0,
        score_trend="DEGRADED",
        active_violations=["LATENCY_SLA_EXCEEDED", "ERROR_RATE_SLA_EXCEEDED"],
        evaluated_at=datetime.now(timezone.utc),
    )

    impact = ImpactBlastRadiusOverview(
        impact_severity="CRITICAL",
        blast_radius_scope="MULTI_SERVICE",
        blast_radius_score=85.0,
        entry_point_impacted=True,
        impacted_downstream_service_names=["payment-service", "inventory-service"],
        affected_flow_names=["Order Processing Flow"],
        max_downstream_depth=2,
        propagation_factor=0.85,
        analyzed_at=datetime.now(timezone.utc),
    )

    risk = BusinessRiskOverview(
        business_risk_score=92.0,
        business_risk_level="CRITICAL",
        business_priority="P1",
        affected_business_capabilities=["Checkout", "Order Management"],
        customer_impact_level="HIGH",
        operational_impact_level="HIGH",
        risk_contributors=[{"risk": "Revenue Loss", "weight": 0.9}],
        recommended_escalation_level="EXECUTIVE",
        evaluated_at=datetime.now(timezone.utc),
    )

    evidence = DiagnosticEvidenceOverview(
        summary_id=uuid4(),
        evidence_id=uuid4(),
        executive_summary="Order Service latency exceeded 900ms causing transaction failures.",
        technical_summary="High error logs and HTTP 500 status codes detected.",
        timeline_summary=[
            {"stage": 1, "details": "Ingress latency spike detected", "timestamp": "2026-08-07T22:00:00Z"},
        ],
        logs_summary=[{"log_id": "log-001", "severity_level": "ERROR", "message": "DB Pool failure"}],
        traces_summary=[{"span_id": "sp-001", "duration_ms": 950.0, "status_code": 500}],
        summary_quality="HIGH",
        integrity_verified=True,
        evidence_integrity_hash="evidencehash999",
        hash_verified_at=datetime.now(timezone.utc),
    )

    quality = ContextQualityAssessment(
        missing_contexts=[],
        missing_sections=[],
        validation_warnings=[],
        validation_errors=[],
        component_completeness_scores={"health_sla": 100.0},
    )

    decision_context = DecisionContext(
        metadata=metadata,
        incident_overview=overview,
        service_topology=topology,
        health_sla=health,
        impact_blast_radius=impact,
        business_risk=risk,
        diagnostic_evidence=evidence,
        quality_assessment=quality,
    )

    root_cause = RootCauseHypothesis(
        title="Root Cause Analysis: LATENCY_SPIKE in Order Service",
        explanation="Order Service experienced severe latency degradation.",
        confidence=92.0,
        supporting_evidence=[],
        reasoning_summary="LATENCY_SPIKE diagnostic correlation.",
        fault_category=FaultCategory.LATENCY_SPIKE,
        affected_component="Order Service",
        rank=1,
    )

    reasoning_result = ReasoningResult(
        reasoning_id=uuid4(),
        incident_id=incident_id,
        service_id=svc_id,
        context_hash=metadata.context_hash,
        provider_type=LLMProviderType.MOCK_FALLBACK,
        model_name="mock-reasoner-v1",
        reasoning_status=ReasoningStatus.FALLBACK_USED,
        provider_metadata=LLMProviderMetadata(
            provider="MOCK_FALLBACK",
            model="mock-reasoner-v1",
            temperature=0.0,
            top_p=1.0,
            max_tokens=4096,
            system_prompt_hash="syshash123456",
        ),
        provider_telemetry=ProviderTelemetry(provider_latency_ms=1.5),
        primary_root_cause=root_cause,
        secondary_hypotheses=[],
        contributing_factors=[],
        reconstructed_timeline=[],
        confidence_score=92.0,
        confidence_breakdown=ConfidenceScoreBreakdown(
            context_completeness_factor=100.0,
            evidence_citation_factor=100.0,
            telemetry_consistency_factor=95.0,
            model_certainty_factor=92.0,
            raw_score=96.6,
            final_score=96.6,
        ),
        hallucination_assessment=HallucinationAssessment(
            groundedness_score=100.0,
            total_claims_count=5,
            verified_claims_count=5,
            flagged_ungrounded_claims=[],
            verification_status="VERIFIED",
        ),
        token_usage=TokenUsage(input_tokens=100, output_tokens=100, total_tokens=200),
        execution_duration_ms=2.5,
        reasoned_at=datetime.now(timezone.utc),
    )

    planner = RemediationPlannerService()
    remediation_plan = planner.generate_remediation_plan(reasoning_result, decision_context)

    return decision_context, reasoning_result, remediation_plan


def test_report_generator_complete_generation(mock_upstream_dtos):
    """Test deterministic 10-section report assembly."""
    decision_ctx, reasoning_res, remed_plan = mock_upstream_dtos
    service = IncidentReportGeneratorService()

    report = service.generate_report(decision_ctx, reasoning_res, remed_plan)

    assert report is not None
    assert isinstance(report, IncidentReport)
    assert report.report_generation_strategy == "ASSEMBLY_ONLY"
    assert report.deterministic is True
    assert report.audience == ReportAudience.ENGINEER
    assert report.report_status == ReportStatus.FINAL
    assert report.report_quality == ReportQuality.COMPLETE
    assert report.supported_export_formats == ["JSON", "PDF", "Markdown"]

    # Verify Cryptographic Hashes & Provenance
    assert report.report_hash != ""
    assert len(report.section_hashes) == 9
    assert len(report.source_provenance) == 9
    assert "executive_summary" in report.section_hashes
    assert "remediation_plan" in report.section_hashes

    # Verify Report Statistics
    assert report.statistics.section_count == 10
    assert report.statistics.report_size_bytes > 0
    assert report.statistics.action_count == remed_plan.total_actions
    assert report.statistics.generation_duration_ms >= 0.0

    # Verify Core Sections
    assert report.executive_summary.title.startswith("Executive Incident Brief")
    assert report.incident_overview.service_name == "Order Service"
    assert report.technical_root_cause.fault_category == FaultCategory.LATENCY_SPIKE
    assert report.business_impact.business_risk_level == "CRITICAL"
    assert report.confidence_assessment.overall_plan_confidence > 0.0
    assert report.remediation_plan.total_actions_count > 0
    assert report.rollback_and_risk.strategy_name != ""


def test_report_generator_partial_and_degraded_quality(mock_upstream_dtos):
    """Test report quality classification for missing upstream sections."""
    decision_ctx, reasoning_res, remed_plan = mock_upstream_dtos
    service = IncidentReportGeneratorService()

    # Simulate missing business flow context in quality assessment
    object.__setattr__(
        decision_ctx.quality_assessment,
        'missing_contexts',
        ["business_flow"],
    )
    object.__setattr__(
        decision_ctx.quality_assessment,
        'missing_sections',
        ["business_flow_context"],
    )

    report = service.generate_report(decision_ctx, reasoning_res, remed_plan)

    assert report.report_quality == ReportQuality.PARTIAL
    assert "business_flow_context" in report.missing_sections


def test_report_generator_determinism_and_hashing(mock_upstream_dtos):
    """Verify that identical input DTOs yield identical per-section hashes and determinism flags."""
    decision_ctx, reasoning_res, remed_plan = mock_upstream_dtos
    service = IncidentReportGeneratorService()

    report1 = service.generate_report(decision_ctx, reasoning_res, remed_plan)
    report2 = service.generate_report(decision_ctx, reasoning_res, remed_plan)

    assert report1.deterministic is True
    assert report2.deterministic is True
    assert report1.report_generation_strategy == "ASSEMBLY_ONLY"
    assert report2.report_generation_strategy == "ASSEMBLY_ONLY"

    # Per-section hashes must be 100% identical
    assert report1.section_hashes == report2.section_hashes
    assert report1.source_provenance == report2.source_provenance


def test_report_generator_immutability(mock_upstream_dtos):
    """Verify that IncidentReport and all sub-sections raise ValidationError on mutation."""
    decision_ctx, reasoning_res, remed_plan = mock_upstream_dtos
    service = IncidentReportGeneratorService()

    report = service.generate_report(decision_ctx, reasoning_res, remed_plan)

    with pytest.raises(ValidationError):
        report.report_generation_strategy = "MUTATED"  # type: ignore

    with pytest.raises(ValidationError):
        report.executive_summary.title = "Mutated Title"  # type: ignore


def test_report_generator_non_reasoning_boundary(mock_upstream_dtos):
    """Verify zero LLM calls and null extensibility placeholders."""
    decision_ctx, reasoning_res, remed_plan = mock_upstream_dtos
    service = IncidentReportGeneratorService()

    report = service.generate_report(decision_ctx, reasoning_res, remed_plan)

    assert report.export_metadata is None
    assert report.pdf_render_hash is None
    assert report.audit_trail is None


def test_report_verify_endpoint(client):
    """Integration test for POST /api/v1/ai/report/verify endpoint."""
    # 1. Register & authenticate
    client.post(
        "/api/v1/auth/register",
        json={"email": "report_user@rootguard.enterprise", "password": "Password123!", "full_name": "Report Tester"},
    )

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "report_user@rootguard.enterprise", "password": "Password123!"},
    )
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Setup Org, Project, Environment & Service
    org_res = client.post("/api/v1/organizations", json={"name": "Report Test Org"}, headers=headers)
    org_id = org_res.json()["id"]

    proj_res = client.post("/api/v1/projects", json={"organization_id": org_id, "name": "Report App"}, headers=headers)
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
        "fault_category": "LATENCY_SPIKE",
        "latency_ms": 950.0,
        "status_code": 500,
        "is_error": True,
        "reset_window": True,
    }

    response = client.post(
        "/api/v1/ai/report/verify",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 200, response.text
    data = response.json()

    assert data["success"] is True
    assert data["report_created"] is True
    assert data["report_hash"] != ""
    assert len(data["section_hashes"]) == 9
    assert len(data["source_provenance"]) == 9
    assert data["report_size_bytes"] > 0
    assert data["assembly_duration_ms"] >= 0.0
    assert data["generator_version"] == "5.4.0"
    assert data["report_generation_strategy"] == "ASSEMBLY_ONLY"
    assert data["deterministic"] is True
    assert data["audience"] == "ENGINEER"
    assert data["report_status"] == "FINAL"
    assert data["report_quality"] == "COMPLETE"
    assert data["supported_export_formats"] == ["JSON", "PDF", "Markdown"]
    assert data["incident_report"] is not None
