"""Unit & Integration Tests for Remediation Planner (Sprint 5.3)."""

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
    LLMProviderMetadata,
    LLMProviderType,
    ProviderTelemetry,
    ReasoningResult,
    ReasoningStatus,
    RemediationPlan,
    RemediationPlanStatus,
    RootCauseHypothesis,
    ServiceTopologyContext,
    TokenUsage,
    BusinessRiskOverview,
)
from app.services.remediation_planner import RemediationPlannerService
from pydantic import ValidationError


@pytest.fixture
def mock_reasoning_result_and_context() -> Tuple[ReasoningResult, DecisionContext]:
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

    return reasoning_result, decision_context


def test_remediation_planner_all_playbooks(mock_reasoning_result_and_context):
    """Test deterministic playbook generation across all 7 fault categories."""
    reasoning_res, decision_ctx = mock_reasoning_result_and_context
    service = RemediationPlannerService()

    categories = [
        FaultCategory.LATENCY_SPIKE,
        FaultCategory.ERROR_RATE_EXPLOSION,
        FaultCategory.DEPENDENCY_FAILURE,
        FaultCategory.RESOURCE_EXHAUSTION,
        FaultCategory.CONFIGURATION_DRIFT,
        FaultCategory.CAPACITY_SATURATION,
        FaultCategory.UNKNOWN,
    ]

    for cat in categories:
        # Override primary root cause fault category
        object.__setattr__(reasoning_res.primary_root_cause, 'fault_category', cat)
        plan = service.generate_remediation_plan(reasoning_res, decision_ctx)

        assert plan is not None
        assert isinstance(plan, RemediationPlan)
        assert plan.plan_status == RemediationPlanStatus.READY
        assert plan.plan_generation_strategy == "TEMPLATE_BASED"
        assert plan.deterministic is True
        assert plan.primary_fault_category == cat
        assert plan.total_actions > 0
        assert len(plan.immediate_actions) > 0
        assert len(plan.short_term_actions) > 0
        assert len(plan.long_term_actions) > 0
        assert plan.matched_playbook != ""
        assert plan.playbook_version != ""
        assert plan.playbook_confidence > 0.0
        assert plan.overall_plan_confidence > 0.0


def test_remediation_planner_determinism(mock_reasoning_result_and_context):
    """Verify that identical input always produces identical remediation plan structure."""
    reasoning_res, decision_ctx = mock_reasoning_result_and_context
    service = RemediationPlannerService()

    plan1 = service.generate_remediation_plan(reasoning_res, decision_ctx)
    plan2 = service.generate_remediation_plan(reasoning_res, decision_ctx)

    assert plan1.deterministic is True
    assert plan2.deterministic is True
    assert plan1.plan_generation_strategy == "TEMPLATE_BASED"
    assert plan2.plan_generation_strategy == "TEMPLATE_BASED"
    assert plan1.matched_playbook == plan2.matched_playbook
    assert plan1.overall_plan_confidence == plan2.overall_plan_confidence
    assert plan1.total_actions == plan2.total_actions

    # Compare immediate action titles
    titles1 = [a.title for a in plan1.immediate_actions]
    titles2 = [a.title for a in plan2.immediate_actions]
    assert titles1 == titles2


def test_remediation_planner_immutability(mock_reasoning_result_and_context):
    """Verify that RemediationPlan and RemediationAction models are frozen."""
    reasoning_res, decision_ctx = mock_reasoning_result_and_context
    service = RemediationPlannerService()

    plan = service.generate_remediation_plan(reasoning_res, decision_ctx)

    with pytest.raises(ValidationError):
        plan.overall_plan_confidence = 99.9  # type: ignore

    with pytest.raises(ValidationError):
        plan.immediate_actions[0].title = "Mutated Title"  # type: ignore


def test_remediation_planner_confidence_calculation(mock_reasoning_result_and_context):
    """Test deterministic weighted overall plan confidence formula."""
    service = RemediationPlannerService()

    conf = service.calculate_overall_plan_confidence(
        reasoning_confidence=90.0,
        context_completeness=100.0,
        groundedness_score=100.0,
        playbook_confidence=98.7,
    )

    # Expected: 0.35*90 + 0.25*100 + 0.25*100 + 0.15*98.7 = 31.5 + 25 + 25 + 14.805 = 96.31
    assert conf == 96.31


def test_remediation_planner_approval_and_execution_ordering(mock_reasoning_result_and_context):
    """Test approval level determination and execution order sequence."""
    reasoning_res, decision_ctx = mock_reasoning_result_and_context
    service = RemediationPlannerService()

    plan = service.generate_remediation_plan(reasoning_res, decision_ctx)

    # Check high blast radius (85.0) assigns DIRECTOR or EXECUTIVE
    assert plan.immediate_actions[0].approval_level in [ApprovalLevel.DIRECTOR, ApprovalLevel.EXECUTIVE, ApprovalLevel.SRE_MANAGER]

    # Verify sequential execution order (1, 2, 3...)
    all_actions = plan.immediate_actions + plan.short_term_actions + plan.long_term_actions
    orders = [a.execution_order for a in all_actions]
    assert orders == list(range(1, len(all_actions) + 1))


def test_remediation_planner_non_execution_boundary(mock_reasoning_result_and_context):
    """Verify zero execution logic and presence of null extensibility placeholders."""
    reasoning_res, decision_ctx = mock_reasoning_result_and_context
    service = RemediationPlannerService()

    plan = service.generate_remediation_plan(reasoning_res, decision_ctx)

    plan_dict = plan.model_dump(mode="json")
    json_str = str(plan_dict).lower()

    # Ensure no executable script blocks exist
    assert "subprocess" not in json_str
    assert "kubectl_apply" not in json_str
    assert "terraform_apply" not in json_str

    # Ensure extensibility placeholders are None
    assert plan.execution_history is None
    assert plan.approvals is None
    assert plan.execution_results is None
    assert plan.automation_metadata is None


def test_remediation_verify_endpoint(client):
    """Integration test for POST /api/v1/ai/remediation/verify endpoint."""
    # 1. Register & authenticate
    client.post(
        "/api/v1/auth/register",
        json={"email": "remediation_user@rootguard.enterprise", "password": "Password123!", "full_name": "Remediation Tester"},
    )

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "remediation_user@rootguard.enterprise", "password": "Password123!"},
    )
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Setup Org, Project, Environment & Service
    org_res = client.post("/api/v1/organizations", json={"name": "Remediation Test Org"}, headers=headers)
    org_id = org_res.json()["id"]

    proj_res = client.post("/api/v1/projects", json={"organization_id": org_id, "name": "Remediation App"}, headers=headers)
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
        "/api/v1/ai/remediation/verify",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 200, response.text
    data = response.json()

    assert data["success"] is True
    assert data["plan_created"] is True
    assert data["planning_duration_ms"] >= 0.0
    assert data["plan_size_bytes"] > 0
    assert data["overall_plan_confidence"] > 0.0
    assert data["highest_priority_action"].startswith("RM-")
    assert data["total_actions"] > 0
    assert data["execution_mode"] == "MANUAL"
    assert data["planner_version"] == "5.3.0"
    assert data["plan_generation_strategy"] == "TEMPLATE_BASED"
    assert data["deterministic"] is True
    assert data["matched_playbook"] == "LATENCY_SPIKE"
    assert data["playbook_version"] == "1.2.0"
    assert data["playbook_confidence"] == 98.7
    assert data["remediation_plan"] is not None
    assert data["remediation_plan"]["execution_history"] is None
