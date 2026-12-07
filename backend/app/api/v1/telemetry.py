"""Telemetry API Router Endpoints."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    ApiKeyContext,
    get_api_key_context,
    get_current_user,
    get_db,
    get_permitted_organization_ids,
    RequirePermission,
    resolve_authorized_organization_id,
)
from app.core.sanitization import sanitize_payload, sanitize_string
from app.models.identity import User
from app.models.project_management import BusinessFlow, Environment, Project, Service
from app.models.telemetry import TelemetrySource
from app.repositories.project_management import BusinessFlowRepository, ServiceRepository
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
    TelemetrySubmitRequest,
    TelemetrySubmitResponse,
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
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest Raw Telemetry Payload",
)
async def ingest_telemetry_event(
    req: TelemetryIngestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    x_request_id: Optional[str] = Header(None, alias="X-Request-ID"),
) -> TelemetryIngestResponse:
    """Ingest, validate, normalize, and queue incoming telemetry payloads."""
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    permitted_org_id_strs = {str(oid) for oid in permitted_org_ids}

    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    # Resolve target organization: explicit payload org, or owning org of source, or primary membership
    if req.organization_id:
        if str(req.organization_id) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User is not authorized for organization '{req.organization_id}'.",
            )
        org_id = req.organization_id
    else:
        source_repo = TelemetrySourceRepository(db)
        source = source_repo.get_by_id(req.source_id) if req.source_id else None
        if source and str(source.organization_id) in permitted_org_id_strs:
            org_id = source.organization_id
        elif len(permitted_org_ids) == 1:
            org_id = permitted_org_ids[0]
        else:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="organization_id is required when user belongs to multiple organizations.",
            )

    from app.services.task_queue import QueueUnavailableException
    RequirePermission("org:write")(
        organization_id=org_id,
        current_user=current_user,
        db=db,
    )
    collector = TelemetryCollectorService(db)
    try:
        return await collector.ingest(req, organization_id=org_id, request_id=x_request_id)
    except QueueUnavailableException as que_err:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(que_err),
            headers={"Retry-After": "5"},
        )


@router.post(
    "/submit",
    response_model=TelemetrySubmitResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit Telemetry from External Applications Authenticated via API Key",
)
async def submit_telemetry_event(
    req: TelemetrySubmitRequest,
    api_key_ctx: ApiKeyContext = Depends(get_api_key_context),
    db: Session = Depends(get_db),
    x_request_id: Optional[str] = Header(None, alias="X-Request-ID"),
) -> TelemetrySubmitResponse:
    """Ingest operational telemetry from genuine external applications using an X-API-Key.

    Strictly scopes and isolates telemetry to the organization of the authenticated API key.
    Enforces service-scoping if the API key is restricted to a single service.
    Deeply sanitizes log messages, errors, and custom JSON payloads to prevent PII/credential leaks.
    """
    org_id = api_key_ctx.organization_id

    # 1. Enforce Service Scoping and Resolution
    svc = None
    if api_key_ctx.service_id is not None:
        # Key is strictly scoped to a specific service
        if req.service_id and req.service_id != api_key_ctx.service_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"API key is restricted to service '{api_key_ctx.service_id}' and cannot submit telemetry for service '{req.service_id}'.",
            )
        svc = db.query(Service).filter(Service.id == api_key_ctx.service_id).first()
        if not svc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Scoped service '{api_key_ctx.service_id}' not found.",
            )
        if req.service_name and req.service_name.strip() != svc.name:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"API key is restricted to service '{svc.name}', but payload specified '{req.service_name}'.",
            )
    else:
        # Key is organization-wide: resolve service from payload
        if not req.service_id and not req.service_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Either 'service_name' or 'service_id' must be specified in the telemetry submission.",
            )

        stmt = (
            select(Service)
            .join(Environment, Service.environment_id == Environment.id)
            .join(Project, Environment.project_id == Project.id)
            .where(Project.organization_id == org_id)
        )
        if req.service_id:
            stmt = stmt.where(Service.id == req.service_id)
        elif req.service_name:
            stmt = stmt.where(Service.name == req.service_name.strip())

        svc = db.execute(stmt).scalar_one_or_none()
        if not svc:
            target_desc = str(req.service_id) if req.service_id else req.service_name
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Service '{target_desc}' was not found in organization '{org_id}'. Please register the service first.",
            )

    # 2. Resolve or Auto-Provision Ingestion TelemetrySource
    source = (
        db.query(TelemetrySource)
        .filter(TelemetrySource.organization_id == org_id, TelemetrySource.is_active == True)
        .first()
    )
    if not source:
        source = TelemetrySource(
            id=uuid.uuid4(),
            organization_id=org_id,
            name="api-key-gateway",
            source_type="CUSTOM_WEBHOOK",
            is_active=True,
            config_json={"description": "Auto-provisioned gateway for external API key telemetry submissions"},
        )
        db.add(source)
        db.commit()
        db.refresh(source)

    # 3. Resolve or Auto-Provision Business Flow for Service Environment
    flow_repo = BusinessFlowRepository(db)
    business_flow_id = None
    if svc.environment_id:
        flows = flow_repo.list_by_environment(svc.environment_id)
        if flows:
            business_flow_id = flows[0].id
        else:
            default_flow = BusinessFlow(
                id=uuid.uuid4(),
                environment_id=svc.environment_id,
                name=f"{svc.name}-flow",
                description="Auto-mapped flow for external telemetry ingestion",
                sla_max_latency_ms=1000,
                version=1,
                status="ACTIVE",
                is_active=True,
            )
            db.add(default_flow)
            db.commit()
            db.refresh(default_flow)
            business_flow_id = default_flow.id

    # 4. Deep recursive PII and credential sanitization
    sanitized_payload = sanitize_payload(req.payload) if req.payload else {}
    if req.message:
        sanitized_payload["message"] = sanitize_string(req.message)
    if req.level:
        sanitized_payload["level"] = req.level

    # 5. Build canonical Ingest Request
    event_timestamp = req.timestamp or datetime.now(timezone.utc)
    if event_timestamp.tzinfo is None:
        event_timestamp = event_timestamp.replace(tzinfo=timezone.utc)

    # Derive error count from status code or explicit field
    derived_error_count = req.error_count
    if derived_error_count is None:
        if req.status_code and req.status_code >= 400:
            derived_error_count = 1
        else:
            derived_error_count = 0

    ingest_req = TelemetryIngestRequest(
        source_id=source.id,
        organization_id=org_id,
        service_id=svc.id,
        business_flow_id=business_flow_id,
        event_type=req.event_type,
        metric_name=req.metric_name,
        metric_value=req.metric_value,
        unit=req.unit or "ms",
        latency_ms=req.latency_ms,
        error_count=derived_error_count,
        request_count=req.request_count or 1,
        status_code=req.status_code or 200,
        trace_id=req.trace_id,
        span_id=req.span_id,
        payload_json=sanitized_payload,
        timestamp=event_timestamp,
    )

    collector = TelemetryCollectorService(db)
    from app.services.task_queue import QueueUnavailableException
    try:
        res = await collector.ingest(ingest_req, organization_id=org_id, request_id=x_request_id)
    except QueueUnavailableException as que_err:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(que_err),
            headers={"Retry-After": "5"},
        )

    if res.status == "REJECTED_DLQ":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Telemetry rejected: {res.message}",
        )

    return TelemetrySubmitResponse(
        status="ACCEPTED",
        event_id=str(res.event_id) if res.event_id else None,
        organization_id=str(org_id),
        service_id=str(svc.id),
        event_type=req.event_type,
        timestamp=event_timestamp.isoformat(),
        message="Telemetry accepted for processing",
        trace_id=req.trace_id,
        request_id=x_request_id,
    )


# --- Telemetry Event Stream ---
@router.get(
    "/events",
    response_model=List[TelemetryEventOut],
    summary="List Normalized Telemetry Events",
)
def list_telemetry_events(
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    source_id: Optional[UUID] = Query(None, description="Filter by Telemetry Source ID"),
    event_type: Optional[str] = Query(None, description="Filter by METRIC, TRACE, LOG, SYNTHETIC"),
    service_id: Optional[UUID] = Query(None, description="Filter by Service ID"),
    business_flow_id: Optional[UUID] = Query(None, description="Filter by Business Flow ID"),
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[TelemetryEventOut]:
    """Retrieve normalized and validated telemetry events for the active organization."""
    org_id = resolve_authorized_organization_id(organization_id, current_user, db)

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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryEventOut:
    """Retrieve details for a single telemetry event within the authorized organization."""
    org_id = resolve_authorized_organization_id(organization_id, current_user, db)

    event_repo = TelemetryEventRepository(db)
    event = event_repo.get_by_id_and_org(event_id, organization_id=org_id)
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
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    permitted_org_id_strs = {str(oid) for oid in permitted_org_ids}

    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    if str(source_in.organization_id) not in permitted_org_id_strs:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"User is not authorized to create telemetry sources for organization '{source_in.organization_id}'.",
        )

    RequirePermission("org:write")(
        organization_id=source_in.organization_id,
        current_user=current_user,
        db=db,
    )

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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[TelemetrySourceOut]:
    """List configured telemetry ingestion sources for the user's workspace."""
    org_id = resolve_authorized_organization_id(organization_id, current_user, db)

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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetrySourceOut:
    """Update settings for an existing telemetry ingestion source."""
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    permitted_org_id_strs = {str(oid) for oid in permitted_org_ids}

    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    source_repo = TelemetrySourceRepository(db)

    if organization_id is not None:
        if str(organization_id) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not authorized for requested organization '{organization_id}'.",
            )
        target_org_id = organization_id
    elif len(permitted_org_ids) == 1:
        target_org_id = permitted_org_ids[0]
    else:
        existing_source = source_repo.get_by_id(source_id)
        if not existing_source or str(existing_source.organization_id) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Telemetry source '{source_id}' not found.",
            )
        target_org_id = existing_source.organization_id

    RequirePermission("org:write")(
        organization_id=target_org_id,
        current_user=current_user,
        db=db,
    )

    updated = source_repo.update_in_org(
        source_id,
        organization_id=target_org_id,
        update_data=source_in.model_dump(exclude_unset=True),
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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Delete a telemetry ingestion source."""
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    permitted_org_id_strs = {str(oid) for oid in permitted_org_ids}

    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    source_repo = TelemetrySourceRepository(db)

    if organization_id is not None:
        if str(organization_id) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not authorized for requested organization '{organization_id}'.",
            )
        target_org_id = organization_id
    elif len(permitted_org_ids) == 1:
        target_org_id = permitted_org_ids[0]
    else:
        existing_source = source_repo.get_by_id(source_id)
        if not existing_source or str(existing_source.organization_id) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Telemetry source '{source_id}' not found.",
            )
        target_org_id = existing_source.organization_id

    RequirePermission("org:write")(
        organization_id=target_org_id,
        current_user=current_user,
        db=db,
    )

    deleted = source_repo.delete_in_org(source_id, organization_id=target_org_id)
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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[DeadLetterTelemetryOut]:
    """Retrieve rejected telemetry items from the Dead Letter Queue (DLQ)."""
    org_id = resolve_authorized_organization_id(organization_id, current_user, db)

    dlq_repo = DeadLetterRepository(db)
    return dlq_repo.list_by_org(org_id, limit=limit)


@router.get(
    "/stats",
    response_model=TelemetryStatsOut,
    summary="Get Telemetry Validation Statistics",
)
def get_telemetry_stats(
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TelemetryStatsOut:
    """Retrieve aggregate telemetry validation statistics and DLQ rule breakdown."""
    org_id = resolve_authorized_organization_id(organization_id, current_user, db)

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


def _resolve_and_authorize_telemetry_service_org(
    *,
    service_id: UUID,
    explicit_org_id: Optional[UUID],
    current_user: User,
    db: Session,
) -> UUID:
    """Resolve owning organization for a telemetry verification target service and enforce org:write."""
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    permitted_org_id_strs = {str(oid) for oid in permitted_org_ids}
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    service_repo = ServiceRepository(db)
    service_org = service_repo.get_organization_id_for_service(service_id)
    if not service_org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{service_id}' not found.",
        )

    if explicit_org_id is not None:
        if str(explicit_org_id) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Not authorized for requested organization '{explicit_org_id}'.",
            )
        if service_org != explicit_org_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Service '{service_id}' not found.",
            )
        org_id = explicit_org_id
    else:
        if str(service_org) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Service '{service_id}' not found.",
            )
        org_id = service_org

    RequirePermission("org:write")(
        organization_id=org_id,
        current_user=current_user,
        db=db,
    )
    return org_id


# --- Business Flow Mapper Verification Endpoint (Sprint 4.2.1) ---
@router.post(
    "/mapper/verify",
    response_model=BusinessFlowMapperVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Business Flow Mapper",
)
def verify_business_flow_mapper(
    req: BusinessFlowMappingRequest,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessFlowMapperVerifyResponse:
    """Interactively map a sample service telemetry request to its BusinessFlowContext DTO."""
    org_id = _resolve_and_authorize_telemetry_service_org(
        service_id=req.service_id,
        explicit_org_id=organization_id,
        current_user=current_user,
        db=db,
    )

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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ServiceHealthVerifyResponse:
    """Interactively evaluate ServiceHealthContext DTO for a service."""
    org_id = _resolve_and_authorize_telemetry_service_org(
        service_id=req.service_id,
        explicit_org_id=organization_id,
        current_user=current_user,
        db=db,
    )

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

    if health_context.health_score < 80.0 or str(health_context.health_status) in ["DEGRADED", "CRITICAL"]:
        try:
            import asyncio
            from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
            from app.services.event_publisher import get_event_publisher

            pub = get_event_publisher()
            asyncio.create_task(
                pub.publish_event(
                    RootGuardEventEnvelope(
                        eventType=RootGuardEventType.SERVICE_HEALTH_DEGRADED,
                        entityType="SERVICE",
                        entityId=flow_context.service_name,
                        organizationId=str(org_id),
                        payload={
                            "service_name": flow_context.service_name,
                            "health_score": health_context.health_score,
                            "health_status": str(health_context.health_status),
                        },
                    )
                )
            )
        except Exception:
            pass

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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ImpactVerifyResponse:
    """Interactively evaluate ImpactContext & TraversalDetails for a service."""
    org_id = _resolve_and_authorize_telemetry_service_org(
        service_id=req.service_id,
        explicit_org_id=organization_id,
        current_user=current_user,
        db=db,
    )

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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RiskVerifyResponse:
    """Interactively evaluate BusinessRiskContext & RiskScoreBreakdown for a service."""
    org_id = _resolve_and_authorize_telemetry_service_org(
        service_id=req.service_id,
        explicit_org_id=organization_id,
        current_user=current_user,
        db=db,
    )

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


@router.get(
    "/live-health",
    status_code=status.HTTP_200_OK,
    summary="Get Real-Time Service Health Context Scores for Active Organization Services",
)
def get_live_service_health(
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve real-time telemetry service health context scores."""
    org_id = resolve_authorized_organization_id(organization_id, current_user, db)

    from app.models.project_management import Environment, Project, Service
    from app.models.telemetry import TelemetryEvent

    services = (
        db.query(Service)
        .join(Environment, Service.environment_id == Environment.id)
        .join(Project, Environment.project_id == Project.id)
        .filter(Project.organization_id == org_id)
        .all()
    )

    if not services:
        return []

    results = []
    for svc in services:
        latest_events = (
            db.query(TelemetryEvent)
            .filter(
                TelemetryEvent.organization_id == org_id,
                TelemetryEvent.service_id == svc.id,
            )
            .order_by(TelemetryEvent.timestamp.desc())
            .limit(20)
            .all()
        )

        if latest_events:
            latencies = [e.latency_ms for e in latest_events if e.latency_ms is not None]
            errors = [1 for e in latest_events if (e.status_code and e.status_code >= 500) or e.event_type == "ERROR"]
            p99_latency = max(latencies) if latencies else 100.0
            error_rate = (len(errors) / len(latest_events)) * 100.0 if latest_events else 0.0

            health_score = max(0.0, min(100.0, 100.0 - (error_rate * 2.0) - (max(0.0, p99_latency - 200.0) / 25.0)))
            health_score = round(health_score, 1)

            status_str = "HEALTHY"
            if health_score < 70.0 or error_rate > 10.0:
                status_str = "CRITICAL"
            elif health_score < 90.0 or error_rate > 2.0 or p99_latency > 300.0:
                status_str = "DEGRADED"

            results.append({
                "service_name": svc.name,
                "health_score": health_score,
                "status": status_str,
                "p99_latency_ms": round(p99_latency, 1),
                "error_rate": round(error_rate, 1),
            })
        else:
            results.append({
                "service_name": svc.name,
                "health_score": 100.0 if svc.health_status == "HEALTHY" else 75.0,
                "status": svc.health_status or "HEALTHY",
                "p99_latency_ms": 120.0,
                "error_rate": 0.0,
            })

    return results





