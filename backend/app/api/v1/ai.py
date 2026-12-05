"""AI Decision Engine API Routes (Sprint 5.1 Context Builder, Sprint 5.2 AI Reasoning Engine, Sprint 5.3 Remediation Planner, Sprint 5.4 AI Incident Report Generator)."""

import json
import uuid
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import RequirePermission, get_current_user, get_db, get_permitted_organization_ids
from app.models.identity import Organization, User
from app.models.incident import IncidentRecord
from app.models.telemetry import TelemetryEvent
from app.repositories.project_management import ServiceRepository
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
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    service_repo = ServiceRepository(db)
    svc = service_repo.get_by_id(req.service_id)
    if not svc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{req.service_id}' not found in database.",
        )
    service_org_id = service_repo.get_organization_id_for_service(svc.id)
    if not service_org_id or service_org_id not in user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{req.service_id}' not found in database.",
        )

    RequirePermission("incident:write")(
        organization_id=service_org_id,
        current_user=current_user,
        db=db,
    )
    org_id = service_org_id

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
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    service_repo = ServiceRepository(db)
    svc = service_repo.get_by_id(req.service_id)
    if not svc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{req.service_id}' not found in database.",
        )
    service_org_id = service_repo.get_organization_id_for_service(svc.id)
    if not service_org_id or service_org_id not in user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{req.service_id}' not found in database.",
        )

    RequirePermission("incident:write")(
        organization_id=service_org_id,
        current_user=current_user,
        db=db,
    )
    org_id = service_org_id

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
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    service_repo = ServiceRepository(db)
    svc = service_repo.get_by_id(req.service_id)
    if not svc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{req.service_id}' not found in database.",
        )
    service_org_id = service_repo.get_organization_id_for_service(svc.id)
    if not service_org_id or service_org_id not in user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{req.service_id}' not found in database.",
        )

    RequirePermission("remediation:execute")(
        organization_id=service_org_id,
        current_user=current_user,
        db=db,
    )
    org_id = service_org_id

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
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    service_repo = ServiceRepository(db)
    svc = service_repo.get_by_id(req.service_id)
    if not svc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{req.service_id}' not found in database.",
        )
    service_org_id = service_repo.get_organization_id_for_service(svc.id)
    if not service_org_id or service_org_id not in user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{req.service_id}' not found in database.",
        )

    RequirePermission("incident:write")(
        organization_id=service_org_id,
        current_user=current_user,
        db=db,
    )
    org_id = service_org_id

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


# --- Real AI Production Analysis Endpoints (Sprint F5.8) ---
class AnalyzeReasoningRequest(BaseModel):
    incident_id: Optional[str] = "INC-9041"
    service_name: Optional[str] = "payment-gateway"
    organization_id: Optional[UUID] = None
    trace_id: Optional[str] = None


class RemediationPlanRequest(BaseModel):
    incident_id: Optional[str] = "INC-9041"
    rca_session_id: Optional[str] = "rca-session-9041"
    service_name: Optional[str] = "payment-gateway"
    organization_id: Optional[UUID] = None
    trace_id: Optional[str] = None


@router.post(
    "/reasoning/analyze",
    status_code=status.HTTP_200_OK,
    summary="Analyze Incident Root Cause via AI Reasoning Engine",
    tags=["AI Decision Engine"],
)
def analyze_incident_root_cause(
    req: AnalyzeReasoningRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Execute AI root cause diagnostic pipeline for a given incident grounded in real telemetry."""
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    if req.organization_id is not None:
        if req.organization_id not in user_org_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not authorized for requested organization '{req.organization_id}'.",
            )
        scoped_org_ids = [req.organization_id]
    else:
        scoped_org_ids = user_org_ids

    inc_id = (req.incident_id or "").strip()
    svc_name = (req.service_name or "").strip()

    # 1. Resolve IncidentRecord from DB bounded strictly by authorized organizations
    incident_record = None
    if inc_id:
        incident_record = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.id == inc_id,
                IncidentRecord.organization_id.in_(scoped_org_ids),
            )
            .first()
        )

    if not incident_record and svc_name:
        incident_record = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.service_name == svc_name,
                IncidentRecord.organization_id.in_(scoped_org_ids),
            )
            .order_by(IncidentRecord.created_at.desc())
            .first()
        )

    if not incident_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{inc_id or svc_name}' not found.",
        )

    RequirePermission("incident:write")(
        organization_id=incident_record.organization_id,
        current_user=current_user,
        db=db,
    )

    target_org_id = str(incident_record.organization_id)
    inc_id = incident_record.id
    svc_name = incident_record.service_name

    # 2. Retrieve relevant TelemetryEvents for incident's organization and target service
    import re
    from datetime import timedelta

    target_trace_id = (getattr(req, "trace_id", None) or getattr(incident_record, "trace_id", None) or "").strip() or None
    if not target_trace_id and incident_record.description:
        trace_match = re.search(r"\b(tr-[a-zA-Z0-9_\-]+)\b", incident_record.description)
        if trace_match:
            target_trace_id = trace_match.group(1)

    service_events = []

    # 2.1 Trace correlation priority: if trace ID is known, prioritize events matching trace ID
    if target_trace_id:
        trace_query = (
            db.query(TelemetryEvent)
            .filter(
                TelemetryEvent.organization_id == incident_record.organization_id,
                TelemetryEvent.trace_id == target_trace_id,
            )
            .order_by(TelemetryEvent.timestamp.desc(), TelemetryEvent.id.desc())
            .limit(100)
            .all()
        )
        if trace_query:
            svc_trace = [
                e for e in trace_query
                if (incident_record.service_id and e.service_id == incident_record.service_id)
                or (e.payload_json and e.payload_json.get("service_name") == svc_name)
                or (e.metric_name and svc_name.lower() in e.metric_name.lower())
            ]
            service_events = svc_trace if svc_trace else trace_query

    # 2.2 Temporal window correlation: bound strictly by incident temporal window [created_at - 15m, created_at + 5m]
    if not service_events:
        inc_created = incident_record.created_at
        if inc_created:
            window_start = inc_created - timedelta(minutes=15)
            window_end = inc_created + timedelta(minutes=5)

            window_events = (
                db.query(TelemetryEvent)
                .filter(
                    TelemetryEvent.organization_id == incident_record.organization_id,
                    TelemetryEvent.timestamp >= window_start,
                    TelemetryEvent.timestamp <= window_end,
                )
                .order_by(TelemetryEvent.timestamp.desc(), TelemetryEvent.id.desc())
                .limit(100)
                .all()
            )

            service_events = [
                e for e in window_events
                if (incident_record.service_id and e.service_id == incident_record.service_id)
                or (e.payload_json and e.payload_json.get("service_name") == svc_name)
                or (e.metric_name and svc_name.lower() in e.metric_name.lower())
            ]
        else:
            service_events = []

    # 3. Build domain contexts
    latest_event = service_events[0] if service_events else None

    mapper_svc = BusinessFlowMapperService()
    flow_context = None
    if latest_event:
        try:
            flow_context = mapper_svc.map_event(db, latest_event)
        except Exception:
            pass

    if not flow_context:
        flow_context = BusinessFlowContext(
            event_id=latest_event.id if latest_event else uuid.uuid4(),
            organization_id=incident_record.organization_id,
            source_id=latest_event.source_id if latest_event else uuid.uuid4(),
            environment_id=uuid.uuid4(),
            environment_name="production",
            environment_type="PROD",
            service_id=incident_record.service_id or uuid.uuid4(),
            service_name=svc_name,
            service_type="MICROSERVICE",
            business_flow_id=uuid.uuid4(),
            business_flow_name="E-Commerce Checkout Pipeline",
            business_flow_version=1,
            flow_sla_max_latency_ms=500.0,
            node_id=f"node-{svc_name}",
            node_name=svc_name,
            is_entry_point=False,
            upstream_node_ids=[],
            downstream_node_ids=[],
            node_criticality="HIGH",
            mapping_status="SUCCESS",
            mapped_at=datetime.now(timezone.utc),
        )

    if service_events:
        avg_latency = sum(e.latency_ms or 0.0 for e in service_events) / len(service_events)
        error_events = [e for e in service_events if (e.status_code and e.status_code >= 400) or (e.error_count and e.error_count > 0)]
        err_rate = (len(error_events) / len(service_events)) * 100.0
        latest_status = latest_event.status_code if latest_event and latest_event.status_code else 200
        latest_is_error = latest_status >= 400 or (latest_event.error_count > 0 if latest_event and latest_event.error_count else False)
        latest_latency = latest_event.latency_ms if latest_event and latest_event.latency_ms else avg_latency
    else:
        avg_latency = 0.0
        err_rate = 0.0
        latest_status = 200
        latest_is_error = False
        latest_latency = 0.0

    health_svc = ServiceHealthEngineService(db)
    health_context = health_svc.evaluate_service_health(
        flow_context=flow_context,
        latency_ms=latest_latency,
        status_code=latest_status,
        is_error=latest_is_error,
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

    if incident_record:
        import hashlib
        parsed_inc_uuid = uuid.uuid4()
        try:
            inc_bytes = hashlib.md5(incident_record.id.encode("utf-8")).digest()
            parsed_inc_uuid = uuid.UUID(bytes=inc_bytes)
        except Exception:
            pass

        incident_ctx = IncidentContext(
            incident_id=parsed_inc_uuid,
            organization_id=incident_record.organization_id,
            environment_id=flow_context.environment_id,
            business_flow_id=flow_context.business_flow_id,
            business_flow_name=flow_context.business_flow_name,
            service_id=flow_context.service_id,
            service_name=svc_name,
            incident_title=incident_record.title,
            incident_description=incident_record.description or f"Anomaly detected on {svc_name}",
            incident_type=IncidentType.SYSTEM_DEGRADATION,
            incident_status=IncidentStatus.OPEN,
            incident_severity=IncidentSeverity.HIGH if incident_record.severity == "HIGH" else IncidentSeverity.CRITICAL,
            incident_priority=IncidentPriority.P1,
            incident_source="TELEMETRY_ENGINE",
            business_risk_score=risk_context.business_risk_score,
            affected_business_capabilities=list(risk_context.affected_business_capabilities),
            impacted_services=[svc_name],
            recommended_owner="Platform SRE",
            generated_at=incident_record.created_at or datetime.now(timezone.utc),
        )
    else:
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
                organization_id=org_id,
                environment_id=flow_context.environment_id,
                business_flow_id=flow_context.business_flow_id,
                business_flow_name=flow_context.business_flow_name,
                service_id=flow_context.service_id,
                service_name=svc_name,
                incident_title=f"Incident on {svc_name}",
                incident_description=f"Automated incident context for {svc_name}",
                incident_type=IncidentType.SYSTEM_DEGRADATION,
                incident_status=IncidentStatus.OPEN,
                incident_severity=IncidentSeverity.HIGH,
                incident_priority=IncidentPriority.P2,
                incident_source="TELEMETRY_ENGINE",
                business_risk_score=risk_context.business_risk_score,
                affected_business_capabilities=list(risk_context.affected_business_capabilities),
                impacted_services=[svc_name],
                recommended_owner="Platform SRE",
                generated_at=datetime.now(timezone.utc),
            )

    # 4. Transform DB telemetry events into raw dict payload for EvidenceStoreService
    raw_events = [
        {
            "id": str(e.id),
            "event_type": e.event_type,
            "latency_ms": e.latency_ms,
            "status_code": e.status_code,
            "error_count": e.error_count,
            "trace_id": e.trace_id,
            "span_id": e.span_id,
            "metric_name": e.metric_name,
            "timestamp": e.timestamp.isoformat() if e.timestamp else None,
            "payload_json": e.payload_json or {},
        }
        for e in service_events
    ]

    # 5. Store & Summarize Evidence
    evidence_store_svc = EvidenceStoreService()
    evidence_dto, _, _, _, _, _ = evidence_store_svc.collect_and_store_evidence(
        db=db,
        incident_context=incident_ctx,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
        raw_telemetry_events=raw_events,
    )

    summarizer_svc = EvidenceSummarizerService(db_session=db)
    evidence_summary, _, _, _ = summarizer_svc.summarize_evidence(evidence_dto)

    # 6. Assemble canonical DecisionContext
    builder_svc = ContextBuilderService()
    decision_context = builder_svc.assemble_context(
        incident_ctx=incident_ctx,
        evidence_sum=evidence_summary,
        risk_ctx=risk_context,
        impact_ctx=impact_context,
        health_ctx=health_context,
        flow_ctx=flow_context,
    )

    # 7. Execute AI Reasoning Engine
    reasoning_svc = AIReasoningEngineService(
        provider_type=LLMProviderType.MOCK_FALLBACK,
        model_name="mock-reasoner-v1",
    )
    result = reasoning_svc.analyze_root_cause(decision_context)

    logs_summary = decision_context.diagnostic_evidence.logs_summary
    traces_summary = decision_context.diagnostic_evidence.traces_summary

    real_logs_count = len([l for l in logs_summary if l.get("log_id") != "PLACEHOLDER"])
    real_traces_count = len([t for t in traces_summary if t.get("trace_id") != "PLACEHOLDER"])

    has_real_evidence = (real_logs_count > 0 or real_traces_count > 0)

    res = {
        "session_id": f"rca-session-{inc_id.replace('INC-', '')}",
        "incident_id": inc_id,
        "provider_type": result.provider_type,
        "model_name": result.model_name,
        "execution_duration_ms": result.execution_duration_ms,
        "confidence_score": result.confidence_score if has_real_evidence else 0.0,
        "reasoning_status": result.reasoning_status if has_real_evidence else "UNVERIFIED",
        "primary_root_cause": {
            "title": result.primary_root_cause.title if has_real_evidence else "Root Cause Analysis: Telemetry Evidence Unavailable",
            "description": result.primary_root_cause.explanation if has_real_evidence else "No telemetry evidence recorded for this organization and service.",
            "fault_category": str(result.primary_root_cause.fault_category) if has_real_evidence else "UNKNOWN",
            "confidence_score": (result.primary_root_cause.confidence / 100.0) if has_real_evidence else 0.0,
        },
        "hypotheses": [
            {
                "id": f"hyp-0{h.rank}",
                "title": h.title if has_real_evidence else f"Hypothesis 0{h.rank}: Telemetry Evidence Pending",
                "description": h.explanation if has_real_evidence else "No real telemetry events recorded to verify hypothesis.",
                "confidence_score": (h.confidence / 100.0) if has_real_evidence else 0.0,
                "status": "CONFIRMED" if (
                    has_real_evidence and h.rank == 1 and h.confidence >= 85.0 and len([
                        c for c in getattr(h, "supporting_evidence", [])
                        if (c.get("is_verified") if isinstance(c, dict) else getattr(c, "is_verified", False))
                        and (c.get("evidence_key") if isinstance(c, dict) else getattr(c, "evidence_key", "")) != "PLACEHOLDER"
                    ]) > 0
                ) else "UNVERIFIED",
            }
            for h in ([result.primary_root_cause] + result.secondary_hypotheses)
        ],
        "telemetry_evidence": {
            "logs_examined": real_logs_count,
            "metrics_examined": 1 if service_events else 0,
            "spans_examined": real_traces_count,
            "sha256_hash": decision_context.diagnostic_evidence.evidence_integrity_hash or "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            "logs": logs_summary if has_real_evidence else [],
            "traces": traces_summary if has_real_evidence else [],
        },
        "explainable_summary": result.primary_root_cause.reasoning_summary if has_real_evidence else "Telemetry evidence unavailable for active organization.",
    }

    # Publish RCA_ANALYSIS_COMPLETED event (safe metadata only)
    try:
        import asyncio
        from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
        from app.services.event_publisher import get_event_publisher

        pub = get_event_publisher()
        session_id = res["session_id"]
        evt = RootGuardEventEnvelope(
            eventType=RootGuardEventType.RCA_ANALYSIS_COMPLETED,
            entityType="RCA_SESSION",
            entityId=session_id,
            organizationId=target_org_id,
            payload={
                "session_id": session_id,
                "incident_id": inc_id,
                "confidence_score": result.confidence_score,
                "primary_root_cause_title": result.primary_root_cause.title,
            },
        )
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(pub.publish_event(evt))
        except RuntimeError:
            asyncio.run(pub.publish_event(evt))
    except Exception:
        pass

    return res


@router.post(
    "/remediation/plan",
    status_code=status.HTTP_200_OK,
    summary="Generate Remediation Plan via Remediation Planner",
    tags=["AI Decision Engine"],
)
def generate_remediation_plan_api(
    req: RemediationPlanRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate deterministic remediation playbook plan for a given incident."""
    user_org_ids = get_permitted_organization_ids(current_user, db)
    if not user_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    if req.organization_id is not None:
        if req.organization_id not in user_org_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not authorized for requested organization '{req.organization_id}'.",
            )
        scoped_org_ids = [req.organization_id]
    else:
        scoped_org_ids = user_org_ids

    inc_id = (req.incident_id or "").strip()
    svc_name = (getattr(req, "service_name", None) or "").strip()

    incident_record = None
    if inc_id:
        incident_record = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.id == inc_id,
                IncidentRecord.organization_id.in_(scoped_org_ids),
            )
            .first()
        )
    if not incident_record and svc_name:
        incident_record = (
            db.query(IncidentRecord)
            .filter(
                IncidentRecord.service_name == svc_name,
                IncidentRecord.organization_id.in_(scoped_org_ids),
            )
            .order_by(IncidentRecord.created_at.desc())
            .first()
        )
    if not incident_record and not inc_id and not svc_name:
        incident_record = (
            db.query(IncidentRecord)
            .filter(IncidentRecord.organization_id.in_(scoped_org_ids))
            .order_by(IncidentRecord.created_at.desc())
            .first()
        )

    if not incident_record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{inc_id or svc_name}' not found." if (inc_id or svc_name) else "No active incident found for remediation plan generation.",
        )

    RequirePermission("remediation:execute")(
        organization_id=incident_record.organization_id,
        current_user=current_user,
        db=db,
    )

    target_org_id = str(incident_record.organization_id)
    inc_id = incident_record.id
    svc_name = incident_record.service_name
    rca_id = req.rca_session_id or f"rca-session-{inc_id.replace('INC-', '')}"

    import hashlib
    parsed_inc_uuid = uuid.uuid4()
    try:
        inc_bytes = hashlib.md5(inc_id.encode("utf-8")).digest()
        parsed_inc_uuid = uuid.UUID(bytes=inc_bytes)
    except Exception:
        pass

    # Retrieve live TelemetryEvents for tenant and service with strict trace and temporal window bounds
    import re
    from datetime import timedelta

    target_trace_id = (getattr(req, "trace_id", None) or getattr(incident_record, "trace_id", None) or "").strip() or None
    if not target_trace_id and incident_record.description:
        trace_match = re.search(r"\b(tr-[a-zA-Z0-9_\-]+)\b", incident_record.description)
        if trace_match:
            target_trace_id = trace_match.group(1)

    service_events = []

    # Trace correlation priority
    if target_trace_id:
        trace_query = (
            db.query(TelemetryEvent)
            .filter(
                TelemetryEvent.organization_id == incident_record.organization_id,
                TelemetryEvent.trace_id == target_trace_id,
            )
            .order_by(TelemetryEvent.timestamp.desc(), TelemetryEvent.id.desc())
            .limit(100)
            .all()
        )
        if trace_query:
            svc_trace = [
                e for e in trace_query
                if (incident_record.service_id and e.service_id == incident_record.service_id)
                or (e.payload_json and e.payload_json.get("service_name") == svc_name)
                or (e.metric_name and svc_name.lower() in e.metric_name.lower())
            ]
            service_events = svc_trace if svc_trace else trace_query

    # Temporal window correlation: strictly bound to [created_at - 15m, created_at + 5m]
    if not service_events:
        inc_created = incident_record.created_at
        if inc_created:
            window_start = inc_created - timedelta(minutes=15)
            window_end = inc_created + timedelta(minutes=5)

            window_events = (
                db.query(TelemetryEvent)
                .filter(
                    TelemetryEvent.organization_id == incident_record.organization_id,
                    TelemetryEvent.timestamp >= window_start,
                    TelemetryEvent.timestamp <= window_end,
                )
                .order_by(TelemetryEvent.timestamp.desc(), TelemetryEvent.id.desc())
                .limit(100)
                .all()
            )

            service_events = [
                e for e in window_events
                if (incident_record.service_id and e.service_id == incident_record.service_id)
                or (e.payload_json and e.payload_json.get("service_name") == svc_name)
                or (e.metric_name and svc_name.lower() in e.metric_name.lower())
            ]
        else:
            service_events = []

    latest_event = service_events[0] if service_events else None
    mapper_svc = BusinessFlowMapperService()
    flow_context = None
    if latest_event:
        try:
            flow_context = mapper_svc.map_event(db, latest_event)
        except Exception:
            pass

    if not flow_context:
        flow_context = BusinessFlowContext(
            event_id=latest_event.id if latest_event else uuid.uuid4(),
            organization_id=incident_record.organization_id,
            source_id=latest_event.source_id if latest_event else uuid.uuid4(),
            environment_id=uuid.uuid4(),
            environment_name="production",
            environment_type="PROD",
            service_id=incident_record.service_id or uuid.uuid4(),
            service_name=svc_name,
            service_type="MICROSERVICE",
            business_flow_id=uuid.uuid4(),
            business_flow_name="E-Commerce Checkout Pipeline",
            business_flow_version=1,
            flow_sla_max_latency_ms=500.0,
            node_id=f"node-{svc_name}",
            node_name=svc_name,
            is_entry_point=False,
            upstream_node_ids=[],
            downstream_node_ids=[],
            node_criticality="HIGH",
            mapping_status="SUCCESS",
            mapped_at=datetime.now(timezone.utc),
        )

    if service_events:
        avg_latency = sum(e.latency_ms or 0.0 for e in service_events) / len(service_events)
        error_events = [e for e in service_events if (e.status_code and e.status_code >= 400) or (e.error_count and e.error_count > 0)]
        err_rate = (len(error_events) / len(service_events)) * 100.0
        latest_status = latest_event.status_code if latest_event and latest_event.status_code else 200
        latest_is_error = latest_status >= 400 or (latest_event.error_count > 0 if latest_event and latest_event.error_count else False)
        latest_latency = latest_event.latency_ms if latest_event and latest_event.latency_ms else avg_latency
    else:
        avg_latency = 0.0
        err_rate = 0.0
        latest_status = 200
        latest_is_error = False
        latest_latency = 0.0

    health_svc = ServiceHealthEngineService(db)
    health_context = health_svc.evaluate_service_health(
        flow_context=flow_context,
        latency_ms=latest_latency,
        status_code=latest_status,
        is_error=latest_is_error,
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

    incident_ctx = IncidentContext(
        incident_id=parsed_inc_uuid,
        organization_id=incident_record.organization_id,
        environment_id=flow_context.environment_id,
        business_flow_id=flow_context.business_flow_id,
        business_flow_name=flow_context.business_flow_name,
        service_id=flow_context.service_id,
        service_name=svc_name,
        incident_title=incident_record.title,
        incident_description=incident_record.description or f"Degradation on {svc_name}",
        incident_type=IncidentType.LATENCY_SLA if latest_latency > 500.0 else IncidentType.SYSTEM_DEGRADATION,
        incident_status=IncidentStatus.OPEN,
        incident_severity=IncidentSeverity.HIGH if incident_record.severity == "HIGH" else IncidentSeverity.CRITICAL,
        incident_priority=IncidentPriority.P1,
        incident_source="TELEMETRY_ENGINE",
        business_risk_score=risk_context.business_risk_score,
        affected_business_capabilities=list(risk_context.affected_business_capabilities),
        impacted_services=[svc_name],
        recommended_owner="Platform SRE",
        generated_at=incident_record.created_at or datetime.now(timezone.utc),
    )

    raw_events = [
        {
            "id": str(e.id),
            "event_type": e.event_type,
            "latency_ms": e.latency_ms,
            "status_code": e.status_code,
            "error_count": e.error_count,
            "trace_id": e.trace_id,
            "span_id": e.span_id,
            "metric_name": e.metric_name,
            "timestamp": e.timestamp.isoformat() if e.timestamp else None,
            "payload_json": e.payload_json or {},
        }
        for e in service_events
    ]

    evidence_store_svc = EvidenceStoreService()
    evidence_dto, _, _, _, _, _ = evidence_store_svc.collect_and_store_evidence(
        db=db,
        incident_context=incident_ctx,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
        raw_telemetry_events=raw_events,
    )

    summarizer_svc = EvidenceSummarizerService(db_session=db)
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

    planner_svc = RemediationPlannerService()
    plan = planner_svc.generate_remediation_plan(
        reasoning_result=reasoning_result,
        decision_context=decision_context,
    )

    plan_id = f"rem-plan-{inc_id.replace('INC-', '')}"

    has_real_evidence = len(service_events) > 0
    pb_category = str(plan.primary_fault_category.value) if has_real_evidence else "UNKNOWN"
    if not has_real_evidence:
        pb_title = f"{svc_name} Diagnostic Observation & Telemetry Collection Playbook"
        pb_rationale = f"No telemetry evidence recorded for {svc_name} within the incident window; recommending diagnostic observation."
    elif pb_category == "LATENCY_SPIKE":
        pb_title = f"{svc_name} Ingress Rate Limiting & Latency Mitigation Playbook"
        pb_rationale = f"Matched {pb_category} fault pattern grounded in live telemetry evidence for {svc_name}."
    elif pb_category == "ERROR_RATE_EXPLOSION":
        pb_title = f"{svc_name} Rollback & Circuit Breaker Recovery Playbook"
        pb_rationale = f"Matched {pb_category} fault pattern grounded in live telemetry evidence for {svc_name}."
    elif pb_category == "DEPENDENCY_FAILURE":
        pb_title = f"{svc_name} Degradation Fallback & Dependency Resiliency Playbook"
        pb_rationale = f"Matched {pb_category} fault pattern grounded in live telemetry evidence for {svc_name}."
    elif pb_category == "RESOURCE_EXHAUSTION":
        pb_title = f"{svc_name} Rolling Restart & Resource Scaling Playbook"
        pb_rationale = f"Matched {pb_category} fault pattern grounded in live telemetry evidence for {svc_name}."
    else:
        pb_title = f"{svc_name} Connection Pool & Capacity Expansion Playbook"
        pb_rationale = f"Matched {pb_category} fault pattern grounded in live telemetry evidence for {svc_name}."

    res = {
        "plan_id": plan_id,
        "incident_id": inc_id,
        "rca_session_id": rca_id,
        "execution_mode": str(plan.execution_mode) if has_real_evidence else "MANUAL_ESCALATION",
        "overall_plan_confidence": plan.overall_plan_confidence if has_real_evidence else 0.0,
        "matched_playbook": {
            "playbook_id": plan.matched_playbook if has_real_evidence else "GENERAL_DIAGNOSTIC_FALLBACK",
            "title": pb_title,
            "category": pb_category,
            "rationale": pb_rationale,
        },
        "immediate_actions": [
            {
                "action_id": act.action_id,
                "title": act.title,
                "description": act.description,
                "risk_level": str(act.risk_level.value if hasattr(act.risk_level, "value") else act.risk_level),
                "approval_level": str(act.approval_level.value if hasattr(act.approval_level, "value") else act.approval_level),
                "automated": (str(act.approval_level) in ["ApprovalLevel.NONE", "NONE"]),
            }
            for act in plan.immediate_actions
        ],
        "rollback_procedures": [
            {
                "step_number": idx + 1,
                "title": f"Rollback Step {idx + 1}",
                "command_summary": step,
            }
            for idx, step in enumerate(plan.rollback_strategy.rollback_steps)
        ],
    }

    # Publish REMEDIATION_ACTION_UPDATED event (SIMULATED execution mode)
    try:
        import asyncio
        from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
        from app.services.event_publisher import get_event_publisher

        pub = get_event_publisher()
        evt = RootGuardEventEnvelope(
            eventType=RootGuardEventType.REMEDIATION_ACTION_UPDATED,
            entityType="REMEDIATION_PLAN",
            entityId=plan_id,
            organizationId=target_org_id,
            payload={
                "plan_id": plan_id,
                "incident_id": inc_id,
                "execution_mode": "SIMULATED",
                "total_actions": len(plan.immediate_actions),
            },
        )
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(pub.publish_event(evt))
        except RuntimeError:
            asyncio.run(pub.publish_event(evt))
    except Exception:
        pass

    return res


@router.get(
    "/remediation/execution/{incident_id}",
    status_code=status.HTTP_200_OK,
    summary="Get Aggregated Remediation Execution State by Incident ID",
)
def get_ai_remediation_execution_state(
    incident_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve aggregated execution state for an incident filtered by tenant organization context."""
    from app.api.v1.remediation import get_remediation_execution_state_by_incident
    return get_remediation_execution_state_by_incident(incident_id=incident_id, current_user=current_user, db=db)



