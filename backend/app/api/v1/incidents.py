"""Incident Intelligence API Routes (Sprint 4.3.1 & 4.3.2)."""

import uuid
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session


from app.api.deps import (
    RequirePermission,
    get_current_user,
    get_db,
    get_permitted_organization_ids,
    resolve_optional_organization_id,
)
from app.models.identity import User
from app.repositories.project_management import ServiceRepository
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


def _resolve_and_authorize_service_for_verification(
    service_id: UUID,
    explicit_org_id: Optional[UUID],
    current_user: User,
    db: Session,
) -> UUID:
    """Validate caller authorization and canonical service tenant ownership.

    1. Verify caller has workspace organization membership (superuser permitted across all orgs).
    2. Lookup service in database and resolve canonical organization ownership via Environment -> Project join.
    3. If service does not exist or has no canonical organization -> HTTP 404 Not Found (non-enumerating).
    4. If explicit organization is provided:
       - Verify caller is authorized for that organization (else HTTP 403 Forbidden).
       - Verify service belongs to that organization (else HTTP 404 Not Found).
       - Authorize target organization.
    5. If explicit organization is omitted:
       - Verify service's canonical organization is in caller's permitted organizations (else HTTP 404 Not Found).
       - Authorize canonical organization.
    6. Enforce incident:write permission within target organization context.
    """
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    permitted_org_id_strs = {str(oid) for oid in permitted_org_ids}
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    service_repo = ServiceRepository(db)
    svc = service_repo.get_by_id(service_id)
    if not svc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{service_id}' not found in database.",
        )

    service_org = service_repo.get_organization_id_for_service(svc.id)
    if not service_org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Service '{service_id}' not found in database.",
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
                detail=f"Service '{service_id}' not found in database.",
            )
        target_org_id = explicit_org_id
    else:
        if str(service_org) not in permitted_org_id_strs:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Service '{service_id}' not found in database.",
            )
        target_org_id = service_org

    RequirePermission("incident:write")(
        organization_id=target_org_id,
        current_user=current_user,
        db=db,
    )
    return target_org_id


@router.post(
    "/generator/verify",
    response_model=IncidentGeneratorVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Development Verification Endpoint for Incident Generator",
)
def verify_incident_generator(
    req: IncidentGeneratorVerifyRequest,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IncidentGeneratorVerifyResponse:
    """Interactively evaluate IncidentGeneratorService for a given service."""
    if organization_id is not None and req.organization_id is not None and organization_id != req.organization_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conflicting organization_id provided in query and request body.",
        )
    explicit_org = organization_id or req.organization_id
    target_org_id = _resolve_and_authorize_service_for_verification(
        service_id=req.service_id,
        explicit_org_id=explicit_org,
        current_user=current_user,
        db=db,
    )

    from datetime import datetime, timezone
    from app.models.telemetry import TelemetryEvent

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=target_org_id,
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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceVerifyResponse:
    """Interactively evaluate EvidenceStoreService collection & SHA-256 integrity persistence."""
    if organization_id is not None and req.organization_id is not None and organization_id != req.organization_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conflicting organization_id provided in query and request body.",
        )
    explicit_org = organization_id or req.organization_id
    target_org_id = _resolve_and_authorize_service_for_verification(
        service_id=req.service_id,
        explicit_org_id=explicit_org,
        current_user=current_user,
        db=db,
    )

    from datetime import datetime, timezone
    from app.models.telemetry import TelemetryEvent

    mock_event = TelemetryEvent(
        id=UUID("00000000-0000-0000-0000-000000000000"),
        organization_id=target_org_id,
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
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SummaryVerifyResponse:
    """Interactively evaluate EvidenceSummarizerService for a given service."""
    if organization_id is not None and req.organization_id is not None and organization_id != req.organization_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conflicting organization_id provided in query and request body.",
        )
    explicit_org = organization_id or req.organization_id
    target_org_id = _resolve_and_authorize_service_for_verification(
        service_id=req.service_id,
        explicit_org_id=explicit_org,
        current_user=current_user,
        db=db,
    )

    from datetime import datetime, timezone
    from app.models.telemetry import TelemetryEvent

    mock_event = TelemetryEvent(
        id=uuid.uuid4(),
        organization_id=target_org_id,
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


# --- Standard CRUD Endpoints for Incidents (Sprint F5.7) ---
@router.get(
    "",
    status_code=status.HTTP_200_OK,
    summary="List active and historical incidents",
)
def list_incidents(
    status_filter: Optional[str] = None,
    severity_filter: Optional[str] = None,
    service_id: Optional[str] = None,
    organization_id: Optional[UUID] = Query(None, description="Optional organization context filter"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve incidents list from database filtered strictly by organization context."""
    target_org_id = resolve_optional_organization_id(organization_id, current_user, db)

    from app.models.incident import IncidentRecord

    if target_org_id:
        query = db.query(IncidentRecord).filter(IncidentRecord.organization_id == target_org_id)
    else:
        if not current_user.memberships:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User has no workspace organization membership.",
            )
        org_ids = [m.organization_id for m in current_user.memberships]
        query = db.query(IncidentRecord).filter(IncidentRecord.organization_id.in_(org_ids))
    if status_filter:
        query = query.filter(IncidentRecord.status == status_filter.upper())
    if severity_filter:
        query = query.filter(IncidentRecord.severity == severity_filter.upper())
    if service_id:
        query = query.filter(IncidentRecord.service_id == service_id)

    db_incidents = query.all()
    return [
        {
            "id": inc.id,
            "title": inc.title,
            "service_name": inc.service_name,
            "severity": inc.severity,
            "status": inc.status,
            "p99_latency_ms": inc.p99_latency_ms,
            "error_rate": inc.error_rate,
            "error_rate_provenance": getattr(inc, "error_rate_provenance", "UNKNOWN") or "UNKNOWN",
            "acknowledged_by": inc.acknowledged_by,
            "acknowledged_at": inc.acknowledged_at.isoformat() if inc.acknowledged_at else None,
            "created_at": inc.created_at.isoformat() if inc.created_at else None,
        }
        for inc in db_incidents
    ]


@router.get(
    "/{incident_id}",
    status_code=status.HTTP_200_OK,
    summary="Get detailed incident context by ID",
)
def get_incident_by_id(
    incident_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve single incident details by ID filtered strictly by organization context."""
    if not current_user.memberships:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    org_ids = [m.organization_id for m in current_user.memberships]

    from app.models.incident import IncidentRecord

    inc = db.query(IncidentRecord).filter(
        IncidentRecord.id == incident_id,
        IncidentRecord.organization_id.in_(org_ids),
    ).first()

    if not inc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident with ID {incident_id} not found.",
        )

    return {
        "id": inc.id,
        "title": inc.title,
        "service_name": inc.service_name,
        "severity": inc.severity,
        "status": inc.status,
        "p99_latency_ms": inc.p99_latency_ms,
        "error_rate": inc.error_rate,
        "error_rate_provenance": getattr(inc, "error_rate_provenance", "UNKNOWN") or "UNKNOWN",
        "acknowledged_by": inc.acknowledged_by,
        "acknowledged_at": inc.acknowledged_at.isoformat() if inc.acknowledged_at else None,
        "created_at": inc.created_at.isoformat() if inc.created_at else None,
    }


class IncidentStatusPatchRequest(BaseModel):
    status: str


class IncidentSeverityPatchRequest(BaseModel):
    severity: str


@router.patch(
    "/{incident_id}/status",
    status_code=status.HTTP_200_OK,
    summary="Update Incident Status and Broadcast Real-Time Event",
)
def update_incident_status(
    incident_id: str,
    req: IncidentStatusPatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update incident status and publish INCIDENT_STATUS_CHANGED event."""
    if not current_user.memberships and not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    permitted_org_ids = get_permitted_organization_ids(current_user, db)

    from app.models.incident import IncidentRecord

    new_status = req.status.upper()
    inc = db.query(IncidentRecord).filter(
        IncidentRecord.id == incident_id,
        IncidentRecord.organization_id.in_(permitted_org_ids),
    ).first()
    if not inc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident with ID {incident_id} not found.",
        )

    # Enforce operational permission on canonical organization
    RequirePermission("incident:write")(
        organization_id=inc.organization_id,
        current_user=current_user,
        db=db,
    )

    inc.status = new_status
    db.commit()
    db.refresh(inc)

    # Publish INCIDENT_STATUS_CHANGED event
    try:
        import asyncio
        from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
        from app.services.event_publisher import get_event_publisher

        pub = get_event_publisher()
        evt = RootGuardEventEnvelope(
            eventType=RootGuardEventType.INCIDENT_STATUS_CHANGED,
            entityType="INCIDENT",
            entityId=incident_id,
            organizationId=str(inc.organization_id),
            payload={"incident_id": incident_id, "status": new_status},
        )
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(pub.publish_event(evt))
        except RuntimeError:
            asyncio.run(pub.publish_event(evt))
    except Exception:
        pass

    return {"incident_id": incident_id, "status": new_status, "updated": True}


@router.patch(
    "/{incident_id}/severity",
    status_code=status.HTTP_200_OK,
    summary="Update Incident Severity and Broadcast Real-Time Event",
)
def update_incident_severity(
    incident_id: str,
    req: IncidentSeverityPatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update incident severity and publish INCIDENT_SEVERITY_UPDATED event."""
    if not current_user.memberships and not current_user.is_superuser:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )
    permitted_org_ids = get_permitted_organization_ids(current_user, db)

    from app.models.incident import IncidentRecord

    new_severity = req.severity.upper()
    inc = db.query(IncidentRecord).filter(
        IncidentRecord.id == incident_id,
        IncidentRecord.organization_id.in_(permitted_org_ids),
    ).first()
    if not inc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident with ID {incident_id} not found.",
        )

    # Enforce operational permission on canonical organization
    RequirePermission("incident:write")(
        organization_id=inc.organization_id,
        current_user=current_user,
        db=db,
    )

    inc.severity = new_severity
    db.commit()
    db.refresh(inc)

    # Publish INCIDENT_SEVERITY_UPDATED event
    try:
        import asyncio
        from app.schemas.events import RootGuardEventEnvelope, RootGuardEventType
        from app.services.event_publisher import get_event_publisher

        pub = get_event_publisher()
        evt = RootGuardEventEnvelope(
            eventType=RootGuardEventType.INCIDENT_SEVERITY_UPDATED,
            entityType="INCIDENT",
            entityId=incident_id,
            organizationId=str(inc.organization_id),
            payload={"incident_id": incident_id, "severity": new_severity},
        )
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(pub.publish_event(evt))
        except RuntimeError:
            asyncio.run(pub.publish_event(evt))
    except Exception:
        pass

    return {"incident_id": incident_id, "severity": new_severity, "updated": True}




