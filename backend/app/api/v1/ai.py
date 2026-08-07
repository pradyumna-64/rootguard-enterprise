"""AI Decision Engine API Routes (Sprint 5.1 Context Builder, Sprint 5.2 AI Reasoning Engine, Sprint 5.3 Remediation Planner, Sprint 5.4 AI Incident Report Generator)."""

import json
import uuid
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import User
from app.models.telemetry import TelemetryEvent
from app.schemas.ai import (
    ContextVerifyRequest,
    ContextVerifyResponse,
    ExecutionMode,
    FaultCategory,
    LLMProviderType,
    ReasoningVerifyRequest,
    ReasoningVerifyResponse,
    RemediationVerifyRequest,
    RemediationVerifyResponse,
    ReportAudience,
    ReportQuality,
    ReportStatus,
    ReportVerifyRequest,
    ReportVerifyResponse,
)
from app.schemas.incident import (
    EvidenceSummary,
    IncidentContext,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
)
from app.schemas.telemetry import BusinessFlowContext, ServiceHealthContext
from app.services.ai_reasoning_engine import AIReasoningEngineService
from app.services.business_flow_mapper import (
    BusinessFlowMapperService,
    ServiceResolutionError,
)
from app.services.business_risk_engine import BusinessRiskEngineService
from app.services.context_builder import ContextBuilderService
from app.services.evidence_store import EvidenceStoreService
from app.services.evidence_summarizer import EvidenceSummarizerService
from app.services.impact_analyzer import ImpactAnalyzerService
from app.services.incident_generator import IncidentGeneratorService
from app.services.incident_report_generator import IncidentReportGeneratorService
from app.services.remediation_planner import RemediationPlannerService
from app.services.service_health_engine import ServiceHealthEngineService

router = APIRouter(prefix="/ai", tags=["AI Decision Engine"])


@router.post(
    "/context/verify",
    response_model=ContextVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for AI Decision Context Builder",
    tags=["AI Decision Engine", "Context Builder"],
)
def verify_context_builder(
    req: ContextVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ContextVerifyResponse:
    """Interactively evaluate ContextBuilderService multi-context fusion pipeline."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization.",
        )
    org_id = current_user.memberships[0].organization_id

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=org_id,
        source_id=UUID("00000000-0000-0000-0000-000000000000"),
        service_id=req.service_id,
        event_type="METRIC",
        metric_name="context_builder_verification_metric",
        latency_ms=req.latency_ms or 500.0,
        timestamp=datetime.now(timezone.utc),
    )

    mapper_svc = BusinessFlowMapperService()
    try:
        flow_context: Optional[BusinessFlowContext] = mapper_svc.map_event(db, mock_event)
    except ServiceResolutionError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    if req.reset_window:
        ServiceHealthEngineService.clear_accumulators()
        BusinessRiskEngineService.clear_history()
        IncidentGeneratorService.clear_cache()

    health_svc = ServiceHealthEngineService(db)
    health_context: ServiceHealthContext = health_svc.evaluate_service_health(
        flow_context=flow_context,
        latency_ms=req.latency_ms,
        status_code=req.status_code,
        is_error=req.is_error,
    )

    impact_svc = ImpactAnalyzerService()
    impact_context, _ = impact_svc.analyze_impact(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
    )

    risk_svc = BusinessRiskEngineService()
    risk_context, _ = risk_svc.evaluate_business_risk(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
    )

    gen_svc = IncidentGeneratorService()
    _, _, _, incident_ctx = gen_svc.generate_incident(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    if not incident_ctx:
        incident_ctx = IncidentContext(
            incident_id=uuid.uuid4(),
            organization_id=flow_context.organization_id,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            incident_title=f"[TEST] Context verification for {flow_context.service_name}",
            incident_description="Verification incident context for Context Builder",
            incident_type=IncidentType.SYSTEM_DEGRADATION,
            incident_status=IncidentStatus.OPEN,
            incident_severity=IncidentSeverity.HIGH,
            incident_priority=IncidentPriority.P2,
            incident_source="CONTEXT_BUILDER_VERIFY",
            business_risk_score=risk_context.business_risk_score,
            affected_business_capabilities=list(risk_context.affected_business_capabilities),
            impacted_services=[flow_context.service_name],
            recommended_owner="Platform Operations Team",
            generated_at=datetime.now(timezone.utc),
        )

    evidence_store_svc = EvidenceStoreService()
    evidence_dto, _, _, _, _, _ = evidence_store_svc.collect_and_store_evidence(
        db=db,
        incident_context=incident_ctx,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    summarizer_svc = EvidenceSummarizerService()
    evidence_summary, _, _, _ = summarizer_svc.summarize_evidence(evidence_dto)

    effective_flow_context = flow_context if req.include_business_flow else None

    builder_svc = ContextBuilderService()
    decision_context = builder_svc.assemble_context(
        incident_ctx=incident_ctx,
        evidence_sum=evidence_summary,
        risk_ctx=risk_context,
        impact_ctx=impact_context,
        health_ctx=health_context,
        flow_ctx=effective_flow_context,
    )

    serialized_bytes = len(json.dumps(decision_context.model_dump(mode="json")).encode("utf-8"))

    return ContextVerifyResponse(
        success=True,
        context_created=True,
        context_hash=decision_context.metadata.context_hash,
        context_size_bytes=serialized_bytes,
        completeness_score=decision_context.metadata.completeness_score,
        ready_for_ai=decision_context.metadata.ready_for_ai,
        assembly_time_ms=decision_context.metadata.assembly_duration_ms,
        assembly_duration_ms=decision_context.metadata.assembly_duration_ms,
        completeness_status=decision_context.metadata.completeness_status,
        validation_status=decision_context.metadata.validation_status,
        missing_contexts=decision_context.quality_assessment.missing_contexts,
        missing_sections=decision_context.quality_assessment.missing_sections,
        validation_errors=decision_context.quality_assessment.validation_errors,
        decision_context=decision_context,
    )


@router.post(
    "/reasoning/verify",
    response_model=ReasoningVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for AI Reasoning Engine",
    tags=["AI Decision Engine", "AI Reasoning Engine"],
)
def verify_ai_reasoning_engine(
    req: ReasoningVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReasoningVerifyResponse:
    """Interactively evaluate AIReasoningEngineService root cause diagnostic pipeline."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization.",
        )
    org_id = current_user.memberships[0].organization_id

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=org_id,
        source_id=UUID("00000000-0000-0000-0000-000000000000"),
        service_id=req.service_id,
        event_type="METRIC",
        metric_name="ai_reasoning_verification_metric",
        latency_ms=req.latency_ms or 650.0,
        timestamp=datetime.now(timezone.utc),
    )

    mapper_svc = BusinessFlowMapperService()
    try:
        flow_context: Optional[BusinessFlowContext] = mapper_svc.map_event(db, mock_event)
    except ServiceResolutionError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    if req.reset_window:
        ServiceHealthEngineService.clear_accumulators()
        BusinessRiskEngineService.clear_history()
        IncidentGeneratorService.clear_cache()

    health_svc = ServiceHealthEngineService(db)
    health_context: ServiceHealthContext = health_svc.evaluate_service_health(
        flow_context=flow_context,
        latency_ms=req.latency_ms,
        status_code=req.status_code,
        is_error=req.is_error,
    )

    impact_svc = ImpactAnalyzerService()
    impact_context, _ = impact_svc.analyze_impact(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
    )

    risk_svc = BusinessRiskEngineService()
    risk_context, _ = risk_svc.evaluate_business_risk(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
    )

    gen_svc = IncidentGeneratorService()
    _, _, _, incident_ctx = gen_svc.generate_incident(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    if not incident_ctx:
        incident_ctx = IncidentContext(
            incident_id=uuid.uuid4(),
            organization_id=flow_context.organization_id,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            incident_title=f"[TEST] AI Reasoning verification for {flow_context.service_name}",
            incident_description="Verification incident context for AI Reasoning Engine",
            incident_type=IncidentType.SYSTEM_DEGRADATION,
            incident_status=IncidentStatus.OPEN,
            incident_severity=IncidentSeverity.CRITICAL,
            incident_priority=IncidentPriority.P1,
            incident_source="AI_REASONING_VERIFY",
            business_risk_score=risk_context.business_risk_score,
            affected_business_capabilities=list(risk_context.affected_business_capabilities),
            impacted_services=[flow_context.service_name],
            recommended_owner="AI Decision Squad",
            generated_at=datetime.now(timezone.utc),
        )

    evidence_store_svc = EvidenceStoreService()
    evidence_dto, _, _, _, _, _ = evidence_store_svc.collect_and_store_evidence(
        db=db,
        incident_context=incident_ctx,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    summarizer_svc = EvidenceSummarizerService()
    evidence_summary, _, _, _ = summarizer_svc.summarize_evidence(evidence_dto)

    builder_svc = ContextBuilderService()
    decision_context = builder_svc.assemble_context(
        incident_ctx=incident_ctx,
        evidence_sum=evidence_summary,
        risk_ctx=risk_context,
        impact_ctx=impact_context,
        health_ctx=health_context,
        flow_ctx=flow_context,
    )

    provider_choice = req.provider_type or LLMProviderType.MOCK_FALLBACK
    if req.use_mock_fallback:
        provider_choice = LLMProviderType.MOCK_FALLBACK

    reasoning_svc = AIReasoningEngineService(
        provider_type=provider_choice,
        model_name=req.model_name or "mock-reasoner-v1",
    )

    reasoning_result = reasoning_svc.analyze_root_cause(decision_context)

    return ReasoningVerifyResponse(
        success=True,
        reasoning_created=True,
        provider_used=reasoning_result.provider_type,
        model_used=reasoning_result.model_name,
        execution_duration_ms=reasoning_result.execution_duration_ms,
        confidence_score=reasoning_result.confidence_score,
        primary_root_cause_title=reasoning_result.primary_root_cause.title,
        fault_category=reasoning_result.primary_root_cause.fault_category,
        reasoning_status=reasoning_result.reasoning_status,
        reasoning_result=reasoning_result,
    )


@router.post(
    "/remediation/verify",
    response_model=RemediationVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for AI Remediation Planner",
    tags=["AI Decision Engine", "Remediation Planner"],
)
def verify_remediation_planner(
    req: RemediationVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RemediationVerifyResponse:
    """Interactively evaluate RemediationPlannerService deterministic playbook generation pipeline."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization.",
        )
    org_id = current_user.memberships[0].organization_id

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=org_id,
        source_id=UUID("00000000-0000-0000-0000-000000000000"),
        service_id=req.service_id,
        event_type="METRIC",
        metric_name="ai_remediation_verification_metric",
        latency_ms=req.latency_ms or 950.0,
        timestamp=datetime.now(timezone.utc),
    )

    mapper_svc = BusinessFlowMapperService()
    try:
        flow_context: Optional[BusinessFlowContext] = mapper_svc.map_event(db, mock_event)
    except ServiceResolutionError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    if req.reset_window:
        ServiceHealthEngineService.clear_accumulators()
        BusinessRiskEngineService.clear_history()
        IncidentGeneratorService.clear_cache()

    health_svc = ServiceHealthEngineService(db)
    health_context: ServiceHealthContext = health_svc.evaluate_service_health(
        flow_context=flow_context,
        latency_ms=req.latency_ms,
        status_code=req.status_code,
        is_error=req.is_error,
    )

    impact_svc = ImpactAnalyzerService()
    impact_context, _ = impact_svc.analyze_impact(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
    )

    risk_svc = BusinessRiskEngineService()
    risk_context, _ = risk_svc.evaluate_business_risk(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
    )

    gen_svc = IncidentGeneratorService()
    _, _, _, incident_ctx = gen_svc.generate_incident(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    if not incident_ctx:
        incident_ctx = IncidentContext(
            incident_id=uuid.uuid4(),
            organization_id=flow_context.organization_id,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            incident_title=f"[TEST] Remediation verification for {flow_context.service_name}",
            incident_description="Verification incident context for Remediation Planner",
            incident_type=IncidentType.SYSTEM_DEGRADATION,
            incident_status=IncidentStatus.OPEN,
            incident_severity=IncidentSeverity.CRITICAL,
            incident_priority=IncidentPriority.P1,
            incident_source="REMEDIATION_VERIFY",
            business_risk_score=risk_context.business_risk_score,
            affected_business_capabilities=list(risk_context.affected_business_capabilities),
            impacted_services=[flow_context.service_name],
            recommended_owner="SRE Remediation Team",
            generated_at=datetime.now(timezone.utc),
        )

    evidence_store_svc = EvidenceStoreService()
    evidence_dto, _, _, _, _, _ = evidence_store_svc.collect_and_store_evidence(
        db=db,
        incident_context=incident_ctx,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    summarizer_svc = EvidenceSummarizerService()
    evidence_summary, _, _, _ = summarizer_svc.summarize_evidence(evidence_dto)

    builder_svc = ContextBuilderService()
    decision_context = builder_svc.assemble_context(
        incident_ctx=incident_ctx,
        evidence_sum=evidence_summary,
        risk_ctx=risk_context,
        impact_ctx=impact_context,
        health_ctx=health_context,
        flow_ctx=flow_context,
    )

    reasoning_svc = AIReasoningEngineService(
        provider_type=LLMProviderType.MOCK_FALLBACK,
        model_name="mock-reasoner-v1",
    )
    reasoning_result = reasoning_svc.analyze_root_cause(decision_context)

    if req.fault_category:
        object.__setattr__(reasoning_result.primary_root_cause, 'fault_category', req.fault_category)

    planner_svc = RemediationPlannerService()
    remediation_plan = planner_svc.generate_remediation_plan(
        reasoning_result=reasoning_result,
        decision_context=decision_context,
    )

    serialized_bytes = len(json.dumps(remediation_plan.model_dump(mode="json")).encode("utf-8"))
    highest_act_str = f"{remediation_plan.immediate_actions[0].action_id}: {remediation_plan.immediate_actions[0].title}" if remediation_plan.immediate_actions else "None"

    return RemediationVerifyResponse(
        success=True,
        plan_created=True,
        planning_duration_ms=remediation_plan.planning_duration_ms,
        plan_size_bytes=serialized_bytes,
        overall_plan_confidence=remediation_plan.overall_plan_confidence,
        highest_priority_action=highest_act_str,
        total_actions=remediation_plan.total_actions,
        execution_mode=remediation_plan.execution_mode,
        planner_version=remediation_plan.planner_version,
        plan_generation_strategy=remediation_plan.plan_generation_strategy,
        deterministic=remediation_plan.deterministic,
        matched_playbook=remediation_plan.matched_playbook,
        playbook_version=remediation_plan.playbook_version,
        playbook_confidence=remediation_plan.playbook_confidence,
        remediation_plan=remediation_plan,
    )


@router.post(
    "/report/verify",
    response_model=ReportVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for AI Incident Report Generator",
    tags=["AI Decision Engine", "Incident Report Generator"],
)
def verify_incident_report_generator(
    req: ReportVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportVerifyResponse:
    """Interactively evaluate IncidentReportGeneratorService deterministic 10-section report assembly pipeline."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization.",
        )
    org_id = current_user.memberships[0].organization_id

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=org_id,
        source_id=UUID("00000000-0000-0000-0000-000000000000"),
        service_id=req.service_id,
        event_type="METRIC",
        metric_name="ai_report_verification_metric",
        latency_ms=req.latency_ms or 950.0,
        timestamp=datetime.now(timezone.utc),
    )

    mapper_svc = BusinessFlowMapperService()
    try:
        flow_context: Optional[BusinessFlowContext] = mapper_svc.map_event(db, mock_event)
    except ServiceResolutionError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    if req.reset_window:
        ServiceHealthEngineService.clear_accumulators()
        BusinessRiskEngineService.clear_history()
        IncidentGeneratorService.clear_cache()

    health_svc = ServiceHealthEngineService(db)
    health_context: ServiceHealthContext = health_svc.evaluate_service_health(
        flow_context=flow_context,
        latency_ms=req.latency_ms,
        status_code=req.status_code,
        is_error=req.is_error,
    )

    impact_svc = ImpactAnalyzerService()
    impact_context, _ = impact_svc.analyze_impact(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
    )

    risk_svc = BusinessRiskEngineService()
    risk_context, _ = risk_svc.evaluate_business_risk(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
    )

    gen_svc = IncidentGeneratorService()
    _, _, _, incident_ctx = gen_svc.generate_incident(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    if not incident_ctx:
        incident_ctx = IncidentContext(
            incident_id=uuid.uuid4(),
            organization_id=flow_context.organization_id,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            service_id=flow_context.service_id,
            service_name=flow_context.service_name,
            incident_title=f"[TEST] Report verification for {flow_context.service_name}",
            incident_description="Verification incident context for Incident Report Generator",
            incident_type=IncidentType.SYSTEM_DEGRADATION,
            incident_status=IncidentStatus.OPEN,
            incident_severity=IncidentSeverity.CRITICAL,
            incident_priority=IncidentPriority.P1,
            incident_source="REPORT_VERIFY",
            business_risk_score=risk_context.business_risk_score,
            affected_business_capabilities=list(risk_context.affected_business_capabilities),
            impacted_services=[flow_context.service_name],
            recommended_owner="SRE Incident Response Lead",
            generated_at=datetime.now(timezone.utc),
        )

    evidence_store_svc = EvidenceStoreService()
    evidence_dto, _, _, _, _, _ = evidence_store_svc.collect_and_store_evidence(
        db=db,
        incident_context=incident_ctx,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    summarizer_svc = EvidenceSummarizerService()
    evidence_summary, _, _, _ = summarizer_svc.summarize_evidence(evidence_dto)

    builder_svc = ContextBuilderService()
    decision_context = builder_svc.assemble_context(
        incident_ctx=incident_ctx,
        evidence_sum=evidence_summary,
        risk_ctx=risk_context,
        impact_ctx=impact_context,
        health_ctx=health_context,
        flow_ctx=flow_context,
    )

    reasoning_svc = AIReasoningEngineService(
        provider_type=LLMProviderType.MOCK_FALLBACK,
        model_name="mock-reasoner-v1",
    )
    reasoning_result = reasoning_svc.analyze_root_cause(decision_context)

    if req.fault_category:
        object.__setattr__(reasoning_result.primary_root_cause, 'fault_category', req.fault_category)

    planner_svc = RemediationPlannerService()
    remediation_plan = planner_svc.generate_remediation_plan(
        reasoning_result=reasoning_result,
        decision_context=decision_context,
    )

    report_svc = IncidentReportGeneratorService()
    incident_report = report_svc.generate_report(
        decision_context=decision_context,
        reasoning_result=reasoning_result,
        remediation_plan=remediation_plan,
        audience=ReportAudience.ENGINEER,
        status=ReportStatus.FINAL,
    )

    serialized_bytes = len(json.dumps(incident_report.model_dump(mode="json")).encode("utf-8"))

    return ReportVerifyResponse(
        success=True,
        report_created=True,
        report_id=incident_report.report_id,
        report_hash=incident_report.report_hash,
        section_hashes=incident_report.section_hashes,
        source_provenance=incident_report.source_provenance,
        report_size_bytes=serialized_bytes,
        assembly_duration_ms=incident_report.assembly_duration_ms,
        generator_version=incident_report.generator_version,
        report_generation_strategy=incident_report.report_generation_strategy,
        deterministic=incident_report.deterministic,
        audience=incident_report.audience,
        report_status=incident_report.report_status,
        report_quality=incident_report.report_quality,
        missing_sections=incident_report.missing_sections,
        supported_export_formats=incident_report.supported_export_formats,
        is_reproducible=incident_report.is_reproducible,
        incident_title=incident_report.incident_overview.incident_title,
        primary_fault_category=incident_report.technical_root_cause.fault_category,
        overall_confidence=incident_report.confidence_assessment.overall_plan_confidence,
        incident_report=incident_report,
    )
