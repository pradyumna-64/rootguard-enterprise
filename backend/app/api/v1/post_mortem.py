"""Post-Mortem Reports and Preventive Guardrails API Router (Sprint F5.13)."""

from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    RequirePermission,
    get_current_user,
    get_db,
    get_permitted_organization_ids,
    resolve_authorized_organization_id,
    resolve_optional_organization_id,
)
from app.models.identity import User
from app.models.incident import IncidentRecord
from app.models.post_mortem import GuardrailEvaluationRecord, PostMortemRecord, PreventiveGuardrailRecord
from app.schemas.post_mortem import (
    GuardrailDecisionRequest,
    GuardrailEvaluationResponse,
    PostMortemReportResponse,
    PostMortemTimelineItem,
    PreventiveGuardrailResponse,
)
from app.services.guardrail_service import GuardrailService
from app.services.post_mortem_generator import PostMortemGeneratorService

router = APIRouter(tags=["Post-Mortem & Preventive Guardrails"])


def _map_post_mortem_response(pm: PostMortemRecord, db: Session) -> PostMortemReportResponse:
    """Map PostMortemRecord DB entity to Pydantic PostMortemReportResponse."""
    timeline_items = [
        PostMortemTimelineItem(
            timestamp=item.get("timestamp", ""),
            event_type=item.get("event_type", ""),
            description=item.get("description", ""),
            actor=item.get("actor", ""),
            hmac_signature=item.get("hmac_signature"),
        )
        for item in (pm.timeline_json or [])
    ]

    guardrails = (
        db.query(PreventiveGuardrailRecord)
        .filter(
            PreventiveGuardrailRecord.organization_id == pm.organization_id,
            PreventiveGuardrailRecord.source_incident_id == pm.incident_id,
        )
        .all()
    )

    guardrail_responses = [
        PreventiveGuardrailResponse(
            id=g.id,
            organization_id=str(g.organization_id),
            source_incident_id=g.source_incident_id,
            service_id=g.service_id,
            business_flow_id=g.business_flow_id,
            rule_signature=g.rule_signature,
            guardrail_name=g.guardrail_name,
            metric_name=g.metric_name,
            comparison_operator=g.comparison_operator,
            threshold_value=g.threshold_value,
            rationale=g.rationale,
            expected_prevention_benefit=g.expected_prevention_benefit,
            confidence_score=g.confidence_score,
            risk_level=g.risk_level,
            status=g.status,
            occurrence_count=g.occurrence_count,
            reviewer=g.reviewer,
            justification=g.justification,
            governance_request_id=g.governance_request_id,
            created_at=g.created_at.isoformat() if g.created_at else None,
            updated_at=g.updated_at.isoformat() if g.updated_at else None,
        )
        for g in guardrails
    ]

    return PostMortemReportResponse(
        id=pm.id,
        organization_id=str(pm.organization_id),
        incident_id=pm.incident_id,
        mttd_seconds=pm.mttd_seconds,
        mttr_seconds=pm.mttr_seconds,
        mttv_seconds=pm.mttv_seconds,
        remediation_duration_seconds=pm.remediation_duration_seconds,
        governance_latency_seconds=pm.governance_latency_seconds,
        executive_summary=pm.executive_summary,
        root_cause_retrospective=pm.root_cause_retrospective,
        timeline=timeline_items,
        report_integrity_hash=pm.report_integrity_hash,
        recommended_guardrails=guardrail_responses,
        created_at=pm.created_at.isoformat() if pm.created_at else None,
    )


@router.post(
    "/incidents/{incident_id}/post-mortem",
    response_model=PostMortemReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate Post-Mortem Report",
)
def generate_post_mortem_report(
    incident_id: str,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostMortemReportResponse:
    """Synthesize post-mortem report and preventive guardrails for a resolved/escalated incident."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    query = db.query(IncidentRecord).filter(
        IncidentRecord.id == incident_id,
        IncidentRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(IncidentRecord.organization_id == org_id)

    incident = query.first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found.",
        )
    canonical_org_id = incident.organization_id
    RequirePermission("org:write")(
        organization_id=canonical_org_id,
        current_user=current_user,
        db=db,
    )

    pm = PostMortemGeneratorService.generate_post_mortem(
        db=db, incident_id=incident_id, organization_id=canonical_org_id
    )
    return _map_post_mortem_response(pm, db)


@router.get(
    "/incidents/{incident_id}/post-mortem",
    response_model=PostMortemReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Incident Post-Mortem Report",
)
def get_post_mortem_report(
    incident_id: str,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostMortemReportResponse:
    """Retrieve existing post-mortem report for an incident."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    query = db.query(PostMortemRecord).filter(
        PostMortemRecord.incident_id == incident_id,
        PostMortemRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(PostMortemRecord.organization_id == org_id)

    pm = query.first()
    if not pm:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Post-mortem report not found for incident '{incident_id}'.",
        )
    return _map_post_mortem_response(pm, db)


@router.get(
    "/post-mortems",
    response_model=List[PostMortemReportResponse],
    status_code=status.HTTP_200_OK,
    summary="List Post-Mortem Reports",
)
def list_post_mortems(
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[PostMortemReportResponse]:
    """List all post-mortem reports for the authenticated user's organization."""
    target_org_id = resolve_authorized_organization_id(organization_id, current_user, db)
    reports = PostMortemGeneratorService.list_post_mortems(db=db, organization_id=target_org_id)
    return [_map_post_mortem_response(pm, db) for pm in reports]


@router.get(
    "/guardrails",
    response_model=List[PreventiveGuardrailResponse],
    status_code=status.HTTP_200_OK,
    summary="List Preventive Guardrails",
)
def list_preventive_guardrails(
    status_filter: Optional[str] = Query(None, alias="status", description="Filter guardrails by status: PROPOSED, HUMAN_REVIEW, APPROVED, REJECTED, ACTIVE, DEACTIVATED"),
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[PreventiveGuardrailResponse]:
    """List preventive guardrails for the authenticated user's organization."""
    target_org_id = resolve_authorized_organization_id(organization_id, current_user, db)

    query = db.query(PreventiveGuardrailRecord).filter(
        PreventiveGuardrailRecord.organization_id == target_org_id
    )
    if status_filter:
        query = query.filter(PreventiveGuardrailRecord.status == status_filter.upper())

    guardrails = query.order_by(PreventiveGuardrailRecord.created_at.desc()).all()

    return [
        PreventiveGuardrailResponse(
            id=g.id,
            organization_id=str(g.organization_id),
            source_incident_id=g.source_incident_id,
            service_id=g.service_id,
            business_flow_id=g.business_flow_id,
            rule_signature=g.rule_signature,
            guardrail_name=g.guardrail_name,
            metric_name=g.metric_name,
            comparison_operator=g.comparison_operator,
            threshold_value=g.threshold_value,
            rationale=g.rationale,
            expected_prevention_benefit=g.expected_prevention_benefit,
            confidence_score=g.confidence_score,
            risk_level=g.risk_level,
            status=g.status,
            occurrence_count=g.occurrence_count,
            reviewer=g.reviewer,
            justification=g.justification,
            governance_request_id=g.governance_request_id,
            created_at=g.created_at.isoformat() if g.created_at else None,
            updated_at=g.updated_at.isoformat() if g.updated_at else None,
        )
        for g in guardrails
    ]


@router.post(
    "/guardrails/{guardrail_id}/decision",
    response_model=PreventiveGuardrailResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit Guardrail Decision",
)
def submit_guardrail_decision(
    guardrail_id: str,
    req: GuardrailDecisionRequest,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PreventiveGuardrailResponse:
    """Submit approval or rejection decision for a proposed guardrail."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    query = db.query(PreventiveGuardrailRecord).filter(
        PreventiveGuardrailRecord.id == guardrail_id,
        PreventiveGuardrailRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(PreventiveGuardrailRecord.organization_id == org_id)

    guardrail = query.first()
    if not guardrail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preventive guardrail '{guardrail_id}' not found.",
        )

    # Enforce operational permission on canonical organization
    RequirePermission("guardrail:write")(
        organization_id=guardrail.organization_id,
        current_user=current_user,
        db=db,
    )

    g = GuardrailService.submit_guardrail_decision(
        db=db,
        guardrail_id=guardrail_id,
        organization_id=guardrail.organization_id,
        decision=req.decision,
        reviewer=req.reviewer or current_user.email,
        justification=req.justification or "Decision submitted via API.",
    )
    return PreventiveGuardrailResponse(
        id=g.id,
        organization_id=str(g.organization_id),
        source_incident_id=g.source_incident_id,
        service_id=g.service_id,
        business_flow_id=g.business_flow_id,
        rule_signature=g.rule_signature,
        guardrail_name=g.guardrail_name,
        metric_name=g.metric_name,
        comparison_operator=g.comparison_operator,
        threshold_value=g.threshold_value,
        rationale=g.rationale,
        expected_prevention_benefit=g.expected_prevention_benefit,
        confidence_score=g.confidence_score,
        risk_level=g.risk_level,
        status=g.status,
        occurrence_count=g.occurrence_count,
        reviewer=g.reviewer,
        justification=g.justification,
        governance_request_id=g.governance_request_id,
        created_at=g.created_at.isoformat() if g.created_at else None,
        updated_at=g.updated_at.isoformat() if g.updated_at else None,
    )


@router.post(
    "/guardrails/{guardrail_id}/activate",
    response_model=PreventiveGuardrailResponse,
    status_code=status.HTTP_200_OK,
    summary="Activate Guardrail",
)
def activate_guardrail(
    guardrail_id: str,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PreventiveGuardrailResponse:
    """Activate an approved guardrail for advisory evaluation."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    query = db.query(PreventiveGuardrailRecord).filter(
        PreventiveGuardrailRecord.id == guardrail_id,
        PreventiveGuardrailRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(PreventiveGuardrailRecord.organization_id == org_id)

    guardrail = query.first()
    if not guardrail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preventive guardrail '{guardrail_id}' not found.",
        )

    # Enforce operational permission on canonical organization
    RequirePermission("guardrail:write")(
        organization_id=guardrail.organization_id,
        current_user=current_user,
        db=db,
    )

    g = GuardrailService.activate_guardrail(
        db=db,
        guardrail_id=guardrail_id,
        organization_id=guardrail.organization_id,
        reviewer=current_user.email,
    )
    return PreventiveGuardrailResponse(
        id=g.id,
        organization_id=str(g.organization_id),
        source_incident_id=g.source_incident_id,
        service_id=g.service_id,
        business_flow_id=g.business_flow_id,
        rule_signature=g.rule_signature,
        guardrail_name=g.guardrail_name,
        metric_name=g.metric_name,
        comparison_operator=g.comparison_operator,
        threshold_value=g.threshold_value,
        rationale=g.rationale,
        expected_prevention_benefit=g.expected_prevention_benefit,
        confidence_score=g.confidence_score,
        risk_level=g.risk_level,
        status=g.status,
        occurrence_count=g.occurrence_count,
        reviewer=g.reviewer,
        justification=g.justification,
        governance_request_id=g.governance_request_id,
        created_at=g.created_at.isoformat() if g.created_at else None,
        updated_at=g.updated_at.isoformat() if g.updated_at else None,
    )


@router.post(
    "/guardrails/{guardrail_id}/deactivate",
    response_model=PreventiveGuardrailResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate Guardrail",
)
def deactivate_guardrail(
    guardrail_id: str,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PreventiveGuardrailResponse:
    """Deactivate an active guardrail."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    query = db.query(PreventiveGuardrailRecord).filter(
        PreventiveGuardrailRecord.id == guardrail_id,
        PreventiveGuardrailRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(PreventiveGuardrailRecord.organization_id == org_id)

    guardrail = query.first()
    if not guardrail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preventive guardrail '{guardrail_id}' not found.",
        )

    # Enforce operational permission on canonical organization
    RequirePermission("guardrail:write")(
        organization_id=guardrail.organization_id,
        current_user=current_user,
        db=db,
    )

    g = GuardrailService.deactivate_guardrail(
        db=db,
        guardrail_id=guardrail_id,
        organization_id=guardrail.organization_id,
        reviewer=current_user.email,
    )
    return PreventiveGuardrailResponse(
        id=g.id,
        organization_id=str(g.organization_id),
        source_incident_id=g.source_incident_id,
        service_id=g.service_id,
        business_flow_id=g.business_flow_id,
        rule_signature=g.rule_signature,
        guardrail_name=g.guardrail_name,
        metric_name=g.metric_name,
        comparison_operator=g.comparison_operator,
        threshold_value=g.threshold_value,
        rationale=g.rationale,
        expected_prevention_benefit=g.expected_prevention_benefit,
        confidence_score=g.confidence_score,
        risk_level=g.risk_level,
        status=g.status,
        occurrence_count=g.occurrence_count,
        reviewer=g.reviewer,
        justification=g.justification,
        governance_request_id=g.governance_request_id,
        created_at=g.created_at.isoformat() if g.created_at else None,
        updated_at=g.updated_at.isoformat() if g.updated_at else None,
    )


@router.get(
    "/guardrails/{guardrail_id}/evaluations",
    response_model=List[GuardrailEvaluationResponse],
    status_code=status.HTTP_200_OK,
    summary="Get Guardrail Evaluations",
)
def get_guardrail_evaluations(
    guardrail_id: str,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[GuardrailEvaluationResponse]:
    """Retrieve advisory telemetry evaluation history for a guardrail."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    # Verify guardrail belongs to permitted tenant
    query = db.query(PreventiveGuardrailRecord).filter(
        PreventiveGuardrailRecord.id == guardrail_id,
        PreventiveGuardrailRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(PreventiveGuardrailRecord.organization_id == org_id)

    gr = query.first()
    if not gr:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preventive guardrail '{guardrail_id}' not found.",
        )
    canonical_org_id = gr.organization_id

    evals = (
        db.query(GuardrailEvaluationRecord)
        .filter(
            GuardrailEvaluationRecord.guardrail_id == guardrail_id,
            GuardrailEvaluationRecord.organization_id == canonical_org_id,
        )
        .order_by(GuardrailEvaluationRecord.evaluated_at.desc())
        .all()
    )

    return [
        GuardrailEvaluationResponse(
            id=e.id,
            organization_id=str(e.organization_id),
            guardrail_id=e.guardrail_id,
            telemetry_source_id=e.telemetry_source_id,
            evaluation_mode=e.evaluation_mode,
            eval_result=e.eval_result,
            metric_value_observed=e.metric_value_observed,
            evaluated_at=e.evaluated_at.isoformat() if e.evaluated_at else None,
        )
        for e in evals
    ]
