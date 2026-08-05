"""Incident Intelligence API Routes (Sprint 4.3.1 & 4.3.2)."""

import uuid
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.identity import User
from app.schemas.incident import (
    EvidenceVerifyRequest,
    EvidenceVerifyResponse,
    IncidentContext,
    IncidentGeneratorVerifyRequest,
    IncidentGeneratorVerifyResponse,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    SummaryVerifyRequest,
    SummaryVerifyResponse,
)
from app.schemas.telemetry import BusinessFlowContext, ServiceHealthContext
from app.services.business_flow_mapper import (
    BusinessFlowMapperService,
    ServiceResolutionError,
)
from app.services.business_risk_engine import BusinessRiskEngineService
from app.services.evidence_store import EvidenceStoreService
from app.services.evidence_summarizer import EvidenceSummarizerService
from app.services.impact_analyzer import ImpactAnalyzerService
from app.services.incident_generator import IncidentGeneratorService
from app.services.service_health_engine import ServiceHealthEngineService

router = APIRouter(prefix="/incidents", tags=["Incident Intelligence", "Incidents"])


@router.post(
    "/generator/verify",
    response_model=IncidentGeneratorVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Incident Generator",
)
def verify_incident_generator(
    req: IncidentGeneratorVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IncidentGeneratorVerifyResponse:
    """Interactively evaluate IncidentGeneratorService for a given service."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization.",
        )
    org_id = current_user.memberships[0].organization_id

    from datetime import datetime, timezone
    from app.models.telemetry import TelemetryEvent

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=org_id,
        source_id=UUID("00000000-0000-0000-0000-000000000000"),
        service_id=req.service_id,
        event_type="METRIC",
        metric_name="incident_verification_metric",
        latency_ms=req.latency_ms or 120.0,
        timestamp=datetime.now(timezone.utc),
    )

    mapper_svc = BusinessFlowMapperService()
    try:
        flow_context: BusinessFlowContext = mapper_svc.map_event(db, mock_event)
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
    created, reason, dedupe_result, incident_ctx = gen_svc.generate_incident(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    _, owner_res = gen_svc._resolve_owner(flow_context.service_name, impact_context.entry_point_impacted)

    return IncidentGeneratorVerifyResponse(
        success=True,
        incident_created=created,
        creation_reason=reason,
        deduplication_result=dedupe_result,
        parent_incident_id=incident_ctx.parent_incident_id if incident_ctx else None,
        owner_resolution=owner_res,
        incident_context=incident_ctx,
    )


# --- Evidence Store Verification Endpoint (Sprint 4.3.2) ---
@router.post(
    "/evidence/verify",
    response_model=EvidenceVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Evidence Store",
)
def verify_evidence_store(
    req: EvidenceVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceVerifyResponse:
    """Interactively evaluate EvidenceStoreService collection & SHA-256 integrity persistence."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization.",
        )
    org_id = current_user.memberships[0].organization_id

    from datetime import datetime, timezone
    from app.models.telemetry import TelemetryEvent

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=org_id,
        source_id=UUID("00000000-0000-0000-0000-000000000000"),
        service_id=req.service_id,
        event_type="METRIC",
        metric_name="evidence_verification_metric",
        latency_ms=req.latency_ms or 120.0,
        timestamp=datetime.now(timezone.utc),
    )

    mapper_svc = BusinessFlowMapperService()
    try:
        flow_context: BusinessFlowContext = mapper_svc.map_event(db, mock_event)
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
    created, reason, dedupe_result, incident_ctx = gen_svc.generate_incident(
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
            incident_title=f"[TEST] Verification incident for {flow_context.service_name}",
            incident_description="Test verification incident context",
            incident_type=IncidentType.SYSTEM_DEGRADATION,
            incident_status=IncidentStatus.OPEN,
            incident_severity=IncidentSeverity.HIGH,
            incident_priority=IncidentPriority.P2,
            incident_source="EVIDENCE_VERIFY",
            business_risk_score=risk_context.business_risk_score,
            affected_business_capabilities=list(risk_context.affected_business_capabilities),
            impacted_services=[flow_context.service_name],
            recommended_owner="Platform Team",
            generated_at=datetime.now(timezone.utc),
        )

    evidence_svc = EvidenceStoreService()
    ev_dto, status_val, duration_ms, hash_val, sizes, missing = evidence_svc.collect_and_store_evidence(
        db=db,
        incident_context=incident_ctx,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    return EvidenceVerifyResponse(
        success=True,
        evidence_created=True,
        collection_status=status_val,
        collection_duration_ms=duration_ms,
        integrity_hash=hash_val,
        snapshot_sizes=sizes,
        missing_sources=missing,
        evidence=ev_dto,
    )


@router.post(
    "/summary/verify",
    response_model=SummaryVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Evidence Summarizer",
)
def verify_evidence_summarizer(
    req: SummaryVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SummaryVerifyResponse:
    """Interactively evaluate EvidenceSummarizerService for a given service."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization.",
        )
    org_id = current_user.memberships[0].organization_id

    from datetime import datetime, timezone
    from app.models.telemetry import TelemetryEvent

    mock_event = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=org_id,
        source_id=uuid.uuid4(),
        service_id=req.service_id,
        event_type="METRIC",
        metric_name="summary_verification_metric",
        latency_ms=req.latency_ms or 120.0,
        timestamp=datetime.now(timezone.utc),
    )

    mapper_svc = BusinessFlowMapperService()
    try:
        flow_context: BusinessFlowContext = mapper_svc.map_event(db, mock_event)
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
            incident_title=f"[TEST] Verification incident for {flow_context.service_name}",
            incident_description="Test verification incident context",
            incident_type=IncidentType.SYSTEM_DEGRADATION,
            incident_status=IncidentStatus.OPEN,
            incident_severity=IncidentSeverity.HIGH,
            incident_priority=IncidentPriority.P2,
            incident_source="SUMMARY_VERIFY",
            business_risk_score=risk_context.business_risk_score,
            affected_business_capabilities=list(risk_context.affected_business_capabilities),
            impacted_services=[flow_context.service_name],
            recommended_owner="Platform Team",
            generated_at=datetime.now(timezone.utc),
        )

    evidence_svc = EvidenceStoreService()
    ev_dto, _, _, _, _, _ = evidence_svc.collect_and_store_evidence(
        db=db,
        incident_context=incident_ctx,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
        risk_context=risk_context,
    )

    from app.models.evidence import IncidentEvidence
    ev_model = db.query(IncidentEvidence).filter_by(evidence_id=ev_dto.evidence_id).first()

    summarizer_svc = EvidenceSummarizerService(db_session=db)
    summary_dto, gen_time_ms, summary_size_bytes, steps = summarizer_svc.summarize_evidence(ev_model)

    return SummaryVerifyResponse(
        success=True,
        summary_created=True,
        summary_generation_time_ms=gen_time_ms,
        integrity_verified=summary_dto.integrity_verified,
        summary_quality=summary_dto.summary_quality,
        summary_size_bytes=summary_size_bytes,
        section_count=11,
        generation_steps=steps,
        summary=summary_dto,
    )


