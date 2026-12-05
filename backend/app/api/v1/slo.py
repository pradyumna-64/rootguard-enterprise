"""API Router for Enterprise SLO Management & Error Budget Policy Engine (Sprint F5.14)."""

from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    RequirePermission,
    get_current_user,
    get_db,
    get_permitted_organization_ids,
    has_demo_viewer_restriction,
    resolve_authorized_organization_id,
    resolve_optional_organization_id,
)
from app.models.identity import User
from app.models.slo import ErrorBudgetEvaluationRecord, ReliabilityPolicyRecord, SLODefinitionRecord
from app.schemas.slo import (
    ErrorBudgetEvaluationResponse,
    ReliabilityPolicyDecisionRequest,
    ReliabilityPolicyResponse,
    SLODefinitionCreate,
    SLODefinitionResponse,
)
from app.services.reliability_policy_engine import ReliabilityPolicyEngine
from app.services.slo_engine import SloEngineService

router = APIRouter(tags=["SLO Management & Error Budget Policies"])


def _map_slo_response(slo: SLODefinitionRecord) -> SLODefinitionResponse:
    return SLODefinitionResponse(
        id=slo.id,
        organization_id=str(slo.organization_id),
        service_id=slo.service_id,
        business_flow_id=slo.business_flow_id,
        slo_name=slo.slo_name,
        slo_type=slo.slo_type,
        target_percentage=slo.target_percentage,
        threshold_value=slo.threshold_value,
        comparison_operator=slo.comparison_operator,
        evaluation_window_minutes=slo.evaluation_window_minutes,
        minimum_sample_count=slo.minimum_sample_count,
        status=slo.status,
        version=slo.version,
        created_at=slo.created_at.isoformat() if slo.created_at else None,
        updated_at=slo.updated_at.isoformat() if slo.updated_at else None,
    )


@router.post(
    "/slos",
    response_model=SLODefinitionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create SLO Definition",
)
def create_slo(
    req: SLODefinitionCreate,
    organization_id: Optional[UUID] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SLODefinitionResponse:
    """Create a new tenant-isolated Service Level Objective target."""
    target_org_id = resolve_authorized_organization_id(organization_id, current_user, db)

    # Enforce operational permission
    RequirePermission("slo:write")(
        organization_id=target_org_id,
        current_user=current_user,
        db=db,
    )

    slo = SloEngineService.create_slo_definition(db=db, organization_id=target_org_id, req=req)
    return _map_slo_response(slo)


@router.get(
    "/slos",
    response_model=List[SLODefinitionResponse],
    status_code=status.HTTP_200_OK,
    summary="List SLO Definitions",
)
def list_slos(
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[SLODefinitionResponse]:
    """List all SLO target definitions for the authenticated user's organization."""
    target_org_id = resolve_authorized_organization_id(organization_id, current_user, db)
    slos = (
        db.query(SLODefinitionRecord)
        .filter(SLODefinitionRecord.organization_id == target_org_id)
        .order_by(SLODefinitionRecord.created_at.desc())
        .all()
    )
    return [_map_slo_response(slo) for slo in slos]


@router.get(
    "/slos/{slo_id}",
    response_model=SLODefinitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get SLO Definition Details",
)
def get_slo(
    slo_id: str,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SLODefinitionResponse:
    """Retrieve details for a specific SLO definition."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    query = db.query(SLODefinitionRecord).filter(
        SLODefinitionRecord.id == slo_id,
        SLODefinitionRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(SLODefinitionRecord.organization_id == org_id)

    slo = query.first()
    if not slo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SLO definition '{slo_id}' not found.",
        )
    return _map_slo_response(slo)


@router.get(
    "/slos/{slo_id}/evaluations",
    response_model=List[ErrorBudgetEvaluationResponse],
    status_code=status.HTTP_200_OK,
    summary="Get Error Budget Evaluations",
)
def get_slo_evaluations(
    slo_id: str,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ErrorBudgetEvaluationResponse]:
    """Retrieve error budget and burn-rate evaluation history for an SLO."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    query = db.query(SLODefinitionRecord).filter(
        SLODefinitionRecord.id == slo_id,
        SLODefinitionRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(SLODefinitionRecord.organization_id == org_id)

    slo = query.first()
    if not slo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SLO definition '{slo_id}' not found.",
        )
    canonical_org_id = slo.organization_id

    if not has_demo_viewer_restriction(current_user, db):
        # Perform on-demand evaluation for authorized non-demo callers; demo_viewer stays strictly read-only
        SloEngineService.evaluate_slo(db=db, slo_id=slo_id, organization_id=canonical_org_id)

    evals = (
        db.query(ErrorBudgetEvaluationRecord)
        .filter(
            ErrorBudgetEvaluationRecord.slo_id == slo_id,
            ErrorBudgetEvaluationRecord.organization_id == canonical_org_id,
        )
        .order_by(ErrorBudgetEvaluationRecord.evaluated_at.desc())
        .all()
    )

    return [
        ErrorBudgetEvaluationResponse(
            id=e.id,
            organization_id=str(e.organization_id),
            slo_id=e.slo_id,
            total_events_measured=e.total_events_measured,
            bad_events_measured=e.bad_events_measured,
            allowed_failure_rate=e.allowed_failure_rate,
            observed_failure_rate=e.observed_failure_rate,
            remaining_budget_percentage=e.remaining_budget_percentage,
            burn_rate_short_window=e.burn_rate_short_window,
            burn_rate_long_window=e.burn_rate_long_window,
            effective_burn_rate=e.effective_burn_rate,
            previous_budget_status=e.previous_budget_status,
            budget_status=e.budget_status,
            evaluated_at=e.evaluated_at.isoformat() if e.evaluated_at else None,
        )
        for e in evals
    ]


@router.get(
    "/reliability-policies",
    response_model=List[ReliabilityPolicyResponse],
    status_code=status.HTTP_200_OK,
    summary="List Reliability Policies",
)
def list_reliability_policies(
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ReliabilityPolicyResponse]:
    """List all reliability policies for the authenticated organization."""
    target_org_id = resolve_authorized_organization_id(organization_id, current_user, db)
    policies = (
        db.query(ReliabilityPolicyRecord)
        .filter(ReliabilityPolicyRecord.organization_id == target_org_id)
        .order_by(ReliabilityPolicyRecord.created_at.desc())
        .all()
    )
    return [
        ReliabilityPolicyResponse(
            id=p.id,
            organization_id=str(p.organization_id),
            slo_id=p.slo_id,
            policy_name=p.policy_name,
            trigger_budget_status=p.trigger_budget_status,
            action_type=p.action_type,
            status=p.status,
            reviewer=p.reviewer,
            justification=p.justification,
            created_at=p.created_at.isoformat() if p.created_at else None,
            updated_at=p.updated_at.isoformat() if p.updated_at else None,
        )
        for p in policies
    ]


@router.post(
    "/reliability-policies/{policy_id}/decision",
    response_model=ReliabilityPolicyResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit Reliability Policy Decision",
)
def submit_policy_decision(
    policy_id: str,
    req: ReliabilityPolicyDecisionRequest,
    organization_id: Optional[UUID] = Query(None, description="Active Workspace Organization ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReliabilityPolicyResponse:
    """Submit an approval or rejection decision for a reliability policy proposal."""
    org_id = resolve_optional_organization_id(organization_id, current_user, db)
    permitted_org_ids = get_permitted_organization_ids(current_user, db)
    if not permitted_org_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no workspace organization membership.",
        )

    query = db.query(ReliabilityPolicyRecord).filter(
        ReliabilityPolicyRecord.id == policy_id,
        ReliabilityPolicyRecord.organization_id.in_(permitted_org_ids),
    )
    if org_id is not None:
        query = query.filter(ReliabilityPolicyRecord.organization_id == org_id)

    policy = query.first()
    if not policy:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reliability policy '{policy_id}' not found.",
        )

    # Enforce operational permission on policy's canonical organization
    RequirePermission("policy:write")(
        organization_id=policy.organization_id,
        current_user=current_user,
        db=db,
    )

    p = ReliabilityPolicyEngine.submit_policy_decision(
        db=db,
        policy_id=policy_id,
        organization_id=policy.organization_id,
        decision=req.decision,
        reviewer=req.reviewer or current_user.email,
        justification=req.justification or "Decision submitted via API.",
    )
    return ReliabilityPolicyResponse(
        id=p.id,
        organization_id=str(p.organization_id),
        slo_id=p.slo_id,
        policy_name=p.policy_name,
        trigger_budget_status=p.trigger_budget_status,
        action_type=p.action_type,
        status=p.status,
        reviewer=p.reviewer,
        justification=p.justification,
        created_at=p.created_at.isoformat() if p.created_at else None,
        updated_at=p.updated_at.isoformat() if p.updated_at else None,
    )
