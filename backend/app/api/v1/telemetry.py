"""Telemetry API Router Endpoints."""

from typing import Any, Dict, List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, RequirePermission
from app.models.identity import User
from app.models.telemetry import TelemetrySource
from app.repositories.telemetry import (
    DeadLetterRepository,
    TelemetryEventRepository,
    TelemetrySourceRepository,
)
from app.schemas.telemetry import (
    BusinessFlowContext,
    BusinessFlowMapperVerifyResponse,
    BusinessFlowMappingRequest,
    BusinessRiskContext,
    DeadLetterTelemetryOut,
    ImpactContext,
    ImpactVerifyRequest,
    ImpactVerifyResponse,
    RiskVerifyRequest,
    RiskVerifyResponse,
    ServiceHealthContext,
    ServiceHealthVerifyRequest,
    ServiceHealthVerifyResponse,
    TelemetryEventOut,
    TelemetryIngestRequest,
    TelemetryIngestResponse,
    TelemetrySourceCreate,
    TelemetrySourceOut,
    TelemetrySourceUpdate,
    TelemetryStatsOut,
)
from app.services.business_flow_mapper import (
    BusinessFlowMapperService,
    ServiceResolutionError,
)
from app.services.business_risk_engine import BusinessRiskEngineService
from app.services.impact_analyzer import ImpactAnalyzerService
from app.services.service_health_engine import ServiceHealthEngineService
from app.services.telemetry_service import TelemetryCollectorService

router = APIRouter(prefix="/telemetry", tags=["Telemetry Stream", "Telemetry"])


# --- Telemetry Ingestion Gateway ---
@router.post(
    "/ingest",
    response_model=TelemetryIngestResponse,
    status_code=status.HTTP_200_OK,
    summary="Ingest Raw Telemetry Payload",
)
def ingest_telemetry_event(
    req: TelemetryIngestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryIngestResponse:
    """Ingest, validate, normalize, and route incoming telemetry payloads.

    Validates 7 core hygiene rules (Missing Service ID, Missing Business Flow ID,
    Invalid Timestamps, Negative Latency/Metrics, Unsupported Telemetry Type,
    Duplicate Event Detection, Malformed Payloads). Rejected payloads are routed
    to the Dead Letter Queue (DLQ).
    """
    # Determine tenant organization context
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization to ingest telemetry.",
        )
    org_id = req.organization_id or current_user.memberships[0].organization_id

    collector = TelemetryCollectorService(db)
    return collector.ingest(req, organization_id=org_id)


# --- Telemetry Event Stream ---
@router.get(
    "/events",
    response_model=List[TelemetryEventOut],
    summary="List Normalized Telemetry Events",
)
def list_telemetry_events(
    source_id: Optional[UUID] = Query(None, description="Filter by Telemetry Source ID"),
    event_type: Optional[str] = Query(None, description="Filter by METRIC, TRACE, LOG, SYNTHETIC"),
    service_id: Optional[UUID] = Query(None, description="Filter by Service ID"),
    business_flow_id: Optional[UUID] = Query(None, description="Filter by Business Flow ID"),
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[TelemetryEventOut]:
    """Retrieve normalized and validated telemetry events for the active organization."""
    if not current_user.memberships:
        return []
    org_id = current_user.memberships[0].organization_id

    event_repo = TelemetryEventRepository(db)
    return event_repo.list_events(
        organization_id=org_id,
        source_id=source_id,
        event_type=event_type,
        service_id=service_id,
        business_flow_id=business_flow_id,
        limit=limit,
    )


@router.get(
    "/events/{event_id}",
    response_model=TelemetryEventOut,
    summary="Get Telemetry Event Details",
)
def get_telemetry_event(
    event_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryEventOut:
    """Retrieve details for a single telemetry event."""
    event_repo = TelemetryEventRepository(db)
    event = event_repo.get_by_id(event_id)
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Telemetry event '{event_id}' not found.",
        )
    return event


# --- Telemetry Sources Management ---
@router.post(
    "/sources",
    response_model=TelemetrySourceOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create Telemetry Ingestion Source",
)
def create_telemetry_source(
    source_in: TelemetrySourceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetrySourceOut:
    """Configure a new telemetry ingestion source (OTLP, Prometheus, CloudWatch, Custom Webhook)."""
    source_repo = TelemetrySourceRepository(db)
    new_source = TelemetrySource(
        organization_id=source_in.organization_id,
        name=source_in.name,
        source_type=source_in.source_type.upper(),
        is_active=source_in.is_active,
        config_json=source_in.config_json or {},
    )
    return source_repo.create(new_source)


@router.get(
    "/sources",
    response_model=List[TelemetrySourceOut],
    summary="List Telemetry Sources",
)
def list_telemetry_sources(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[TelemetrySourceOut]:
    """List configured telemetry ingestion sources for the user's workspace."""
    if not current_user.memberships:
        return []
    org_id = current_user.memberships[0].organization_id

    source_repo = TelemetrySourceRepository(db)
    return source_repo.list_by_org(org_id)


@router.put(
    "/sources/{source_id}",
    response_model=TelemetrySourceOut,
    summary="Update Telemetry Source",
)
def update_telemetry_source(
    source_id: UUID,
    source_in: TelemetrySourceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetrySourceOut:
    """Update settings for an existing telemetry ingestion source."""
    source_repo = TelemetrySourceRepository(db)
    updated = source_repo.update(
        source_id, update_data=source_in.model_dump(exclude_unset=True)
    )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Telemetry source '{source_id}' not found.",
        )
    return updated


@router.delete(
    "/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Telemetry Source",
)
def delete_telemetry_source(
    source_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete a telemetry ingestion source."""
    source_repo = TelemetrySourceRepository(db)
    deleted = source_repo.delete(source_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Telemetry source '{source_id}' not found.",
        )


# --- Dead Letter Queue & Validation Statistics ---
@router.get(
    "/dead-letter",
    response_model=List[DeadLetterTelemetryOut],
    summary="Inspect Dead Letter Queue Items",
)
def list_dead_letter_events(
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[DeadLetterTelemetryOut]:
    """Retrieve rejected telemetry items from the Dead Letter Queue (DLQ)."""
    if not current_user.memberships:
        return []
    org_id = current_user.memberships[0].organization_id

    dlq_repo = DeadLetterRepository(db)
    return dlq_repo.list_by_org(org_id, limit=limit)


@router.get(
    "/stats",
    response_model=TelemetryStatsOut,
    summary="Get Telemetry Validation Statistics",
)
def get_telemetry_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryStatsOut:
    """Retrieve aggregate telemetry validation statistics and DLQ rule breakdown."""
    if not current_user.memberships:
        return TelemetryStatsOut(
            total_ingested=0,
            validated_events=0,
            dead_letter_events=0,
            rejection_breakdown={},
        )
    org_id = current_user.memberships[0].organization_id

    event_repo = TelemetryEventRepository(db)
    dlq_repo = DeadLetterRepository(db)

    validated_cnt = event_repo.count_by_org(org_id)
    dlq_cnt = dlq_repo.count_by_org(org_id)
    breakdown = dlq_repo.breakdown_by_rule(org_id)

    return TelemetryStatsOut(
        total_ingested=validated_cnt + dlq_cnt,
        validated_events=validated_cnt,
        dead_letter_events=dlq_cnt,
        rejection_breakdown=breakdown,
    )


# --- Business Flow Mapper Verification Endpoint (Sprint 4.2.1) ---
@router.post(
    "/mapper/verify",
    response_model=BusinessFlowMapperVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Business Flow Mapper",
)
def verify_business_flow_mapper(
    req: BusinessFlowMappingRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessFlowMapperVerifyResponse:
    """Interactively map a sample service telemetry request to its BusinessFlowContext DTO."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must belong to a Workspace/Organization.",
        )
    org_id = current_user.memberships[0].organization_id

    # Create dummy TelemetryEvent for mapping verification
    from datetime import datetime, timezone
    from app.models.telemetry import TelemetryEvent

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=org_id,
        source_id=UUID("00000000-0000-0000-0000-000000000000"),
        service_id=req.service_id,
        event_type=req.event_type,
        metric_name=req.metric_name or "verification_metric",
        latency_ms=req.latency_ms or 100.0,
        timestamp=req.timestamp or datetime.now(timezone.utc),
    )

    mapper_svc = BusinessFlowMapperService()
    try:
        context: BusinessFlowContext = mapper_svc.map_event(db, mock_event)
        return BusinessFlowMapperVerifyResponse(
            success=True,
            mapped_context=context,
        )
    except ServiceResolutionError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


# --- Service Health Engine Verification Endpoint (Sprint 4.2.2) ---
@router.post(
    "/health/verify",
    response_model=ServiceHealthVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Service Health Engine",
)
def verify_service_health_engine(
    req: ServiceHealthVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ServiceHealthVerifyResponse:
    """Interactively evaluate ServiceHealthContext DTO for a service."""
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
        metric_name="health_verification_metric",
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

    health_svc = ServiceHealthEngineService(db)
    health_context: ServiceHealthContext = health_svc.evaluate_service_health(
        flow_context=flow_context,
        latency_ms=req.latency_ms,
        status_code=req.status_code,
        is_error=req.is_error,
    )

    return ServiceHealthVerifyResponse(
        success=True,
        health_context=health_context,
    )


# --- Impact Analyzer Verification Endpoint (Sprint 4.2.3) ---
@router.post(
    "/impact/verify",
    response_model=ImpactVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Impact Analyzer",
)
def verify_impact_analyzer(
    req: ImpactVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ImpactVerifyResponse:
    """Interactively evaluate ImpactContext & TraversalDetails for a service."""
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
        metric_name="impact_verification_metric",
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

    health_svc = ServiceHealthEngineService(db)
    health_context: ServiceHealthContext = health_svc.evaluate_service_health(
        flow_context=flow_context,
        latency_ms=req.latency_ms,
        status_code=req.status_code,
        is_error=req.is_error,
    )

    impact_svc = ImpactAnalyzerService()
    impact_context, traversal_details = impact_svc.analyze_impact(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
    )

    return ImpactVerifyResponse(
        success=True,
        impact_context=impact_context,
        traversal_details=traversal_details,
    )


# --- Business Risk Engine Verification Endpoint (Sprint 4.2.4) ---
@router.post(
    "/risk/verify",
    response_model=RiskVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Business Risk Engine",
)
def verify_business_risk_engine(
    req: RiskVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskVerifyResponse:
    """Interactively evaluate BusinessRiskContext & RiskScoreBreakdown for a service."""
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
        metric_name="risk_verification_metric",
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
    risk_context, breakdown = risk_svc.evaluate_business_risk(
        db=db,
        flow_context=flow_context,
        health_context=health_context,
        impact_context=impact_context,
    )

    return RiskVerifyResponse(
        success=True,
        business_risk_context=risk_context,
        score_breakdown=breakdown,
    )




